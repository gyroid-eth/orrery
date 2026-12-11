from pathlib import Path
from xml.etree import ElementTree

import pytest

from scripts.ci_reader_browser import TEST_IDS, verify_report


CASES = tuple(
    (f"tests.{Path(filename).stem}", name)
    for filename, name in (node_id.split("::") for node_id in TEST_IDS)
)


def write_report(path, cases=CASES, *, outcome=None):
    suite = ElementTree.Element("testsuite")
    for classname, name in cases:
        ElementTree.SubElement(suite, "testcase", classname=classname, name=name)
    if outcome:
        ElementTree.SubElement(suite[-1], outcome)
    ElementTree.ElementTree(suite).write(path)


def test_reader_report_accepts_all_twenty_eight_cases_in_any_order(tmp_path):
    assert len(set(CASES)) == len(CASES) == 28
    assert len({classname for classname, _ in CASES}) == 13
    report = tmp_path / "reader-browser.xml"
    write_report(report, reversed(CASES))
    verify_report(report)


@pytest.mark.parametrize("cases", [
    (),
    CASES[:-1],
    (*CASES[:-1], CASES[0]),
    (*CASES[:-1], (CASES[-1][0], "unrelated_case")),
    (*CASES[:-1], ("tests.unrelated_file", CASES[-1][1])),
    tuple((classname, name.replace("[codex]", "[claude]")) for classname, name in CASES),
])
def test_reader_report_rejects_missing_or_unexpected_ids(tmp_path, cases):
    report = tmp_path / "reader-browser.xml"
    write_report(report, cases)
    with pytest.raises(ValueError, match="Required browser test IDs differ"):
        verify_report(report)


@pytest.mark.parametrize("outcome", ["skipped", "failure", "error"])
def test_reader_report_requires_success_for_every_case(tmp_path, outcome):
    report = tmp_path / "reader-browser.xml"
    write_report(report, outcome=outcome)
    with pytest.raises(ValueError, match=f"reported {outcome}"):
        verify_report(report)


def test_reader_report_rejects_missing_or_invalid_xml(tmp_path):
    report = tmp_path / "reader-browser.xml"
    with pytest.raises(FileNotFoundError):
        verify_report(report)
    report.write_text("<testsuite>")
    with pytest.raises(ElementTree.ParseError):
        verify_report(report)
