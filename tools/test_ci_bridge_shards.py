from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.ci_bridge_shards import partition, verify


def test_partition_preserves_file_groups_and_every_node():
    nodes = [f"test_{i}.py::test_{j}" for i in range(6) for j in range(i+1)]
    shards = partition(nodes, 3)
    assert Counter(n for s in shards for n in s) == Counter(nodes)
    for i in range(6):
        assert sum(any(n.startswith(f"test_{i}.py::") for n in s) for s in shards) == 1
    assert [set(s) for s in partition(list(reversed(nodes)), 3)] == [set(s) for s in shards]


def test_four_shards_balance_measured_files_and_count_unlisted_cases():
    heavy = ["tests/test_prompt_submission_e2e.py::test_one"]
    a, b, c, d, e = [
        [f"tests/test_{name}.py::test_{i}" for i in range(size)]
        for name, size in zip("abcde", (4, 3, 2, 1, 1))
    ]
    nodes = e + d + c + b + a + heavy
    assert partition(nodes, 4) == [heavy, a, b + e, c + d]


def test_real_pytest_shards_and_rejects_missing_evidence(tmp_path):
    root = Path(__file__).resolve().parents[1] / 'scripts'
    for i in range(3):
        (tmp_path / f"test_{i}.py").write_text(
            "import pytest\n"
            "@pytest.mark.parametrize('arg', [1, 2])\n"
            "def test_pass(arg): assert arg > 0\n"
            "@pytest.mark.skip(reason='fixture')\n"
            "def test_skip(): pass\n"
        )
    records=[]
    for i in range(3):
        path=tmp_path/f"bridge-shard-{i}.json"
        p=subprocess.run([sys.executable,"-m","pytest","-q","-p","ci_bridge_shards",
                          "--bridge-shard-index",str(i),"--bridge-shard-count","3",
                          "--bridge-shard-evidence",str(path)],
                         cwd=tmp_path,env={**os.environ,"PYTHONPATH":str(root)},
                         capture_output=True,text=True)
        assert p.returncode==0,p.stdout+p.stderr
        records.append(json.loads(path.read_text()))
    assert verify(records,3)["outcomes"]=={"passed":6,"skipped":3}
    records[0]["terminal"].pop()
    with pytest.raises(ValueError,match="missing or duplicate execution"):
        verify(records,3)


def test_merge_reports_preserves_xml_and_rejects_duplicate_or_missing_shards(tmp_path):
    from xml.etree import ElementTree as ET
    from scripts.ci_bridge_shards import digest, merge_reports
    nodes = [digest("test_a.py::test_a"), digest("test_b.py::test_b")]
    for i, node in enumerate(nodes):
        folder = tmp_path / f"artifact-{i}"
        folder.mkdir()
        (folder / f"bridge-shard-{i}.json").write_text(json.dumps({
            "index": i, "count": 2, "collected": sorted(nodes), "selected": [node],
            "terminal": [[node, "passed"]], "exitstatus": 0, "seconds": 1,
            "sha": os.environ.get("GITHUB_SHA", ""),
        }))
        (folder / f"bridge-shard-{i}.xml").write_text(
            f'<testsuites><testsuite time="1"><testcase classname="fixture" name="case{i}"/></testsuite></testsuites>'
        )
    output = tmp_path / "bridge.xml"
    assert merge_reports(tmp_path, 2, output)["collected"] == 2
    assert len(list(ET.parse(output).iter("testcase"))) == 2
    duplicate = tmp_path / "duplicate"
    duplicate.mkdir()
    (duplicate / "bridge-shard-0.xml").write_text("<testsuite/>")
    with pytest.raises(ValueError, match="duplicate"):
        merge_reports(tmp_path, 2, output)
    (duplicate / "bridge-shard-0.xml").unlink()
    (tmp_path / "artifact-1" / "bridge-shard-1.xml").unlink()
    with pytest.raises(ValueError, match="missing"):
        merge_reports(tmp_path, 2, output)


@pytest.mark.parametrize("fault, message", [
    ("missing", "missing or duplicate shard evidence"),
    ("revision", "revision mismatch"),
    ("failed", "collection mismatch or pytest failure"),
    ("overlap", "shards overlap or fail to cover"),
    ("collection", "collection mismatch"),
])
def test_aggregate_fails_closed(monkeypatch, fault, message):
    monkeypatch.setenv("GITHUB_SHA", "expected")
    records = [
        {"index": i, "count": 2, "sha": "expected",
         "collected": ["a", "b"], "selected": [node],
         "terminal": [[node, "passed"]], "exitstatus": 0, "seconds": 1}
        for i, node in enumerate(["a", "b"])
    ]
    if fault == "missing":
        records.pop()
    elif fault == "revision":
        records[1]["sha"] = "different"
    elif fault == "failed":
        records[1]["exitstatus"] = 1
    elif fault == "overlap":
        records[1]["selected"] = ["a"]
        records[1]["terminal"] = [["a", "passed"]]
    elif fault == "collection":
        records[1]["collected"] = ["a", "c"]
    with pytest.raises(ValueError, match=message):
        verify(records, 2)
