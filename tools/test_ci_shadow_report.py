from pathlib import Path
from xml.etree import ElementTree

import pytest

from scripts.ci_reader_browser import TEST_IDS
from scripts.ci_shadow_report import FULL, report


def results(directory, step, seconds, cases, *, classname="synthetic"):
    suite = ElementTree.Element("testsuite", time=str(seconds))
    for name, *outcomes in cases:
        case = ElementTree.SubElement(suite, "testcase", classname=classname, name=name)
        for outcome in outcomes:
            if outcome:
                ElementTree.SubElement(case, outcome)
    ElementTree.ElementTree(suite).write(directory / f"{step}.xml")


def test_shadow_report_detects_skipped_and_outside_failures(tmp_path):
    results(tmp_path, "mini-graph", 2, [("shared", None), ("skip-in-candidate", "skipped")])
    results(tmp_path, "bridge", 8, [
        ("outside", "error"), ("shared", "failure"), ("skip-in-candidate", "failure"),
    ])
    results(tmp_path, "reader-browser", 1, [("reader", None)])
    results(tmp_path, "bridge-e2e", 5, [("healthy", None)])
    results(tmp_path, "tools", 2, [("docs", None)])
    results(tmp_path, "hygiene", 1, [("docs", None)])

    summary = report(tmp_path, "mini-graph", "failure", "a" * 40)
    assert "| Candidate | 2 | 0 | 3.00 |" in summary
    assert "| Full suite | 6 | 3 | 18.00 |" in summary
    assert "pytest failures outside the candidate: **2**" in summary
    assert "cases with different outcomes: **1**" in summary
    assert "descriptor failures outside the candidate: **1**" in summary
    assert "Full minus candidate pytest step time: **15.00 s**" in summary


def test_decode_ring_failure_counts_on_both_sides_when_bridge_skips_it(tmp_path):
    name = "test_decode_throughput_shapes_the_mini_motion_ring"
    classname = "tests.test_mini_decode_ring"
    results(tmp_path, "mini-graph", 2, [(name, "failure")], classname=classname)
    results(tmp_path, "bridge", 3, [(name, "skipped")], classname=classname)
    results(tmp_path, "reader-browser", 1, [("reader", None)])
    results(tmp_path, "bridge-e2e", 5, [("transport", None)])
    results(tmp_path, "tools", 2, [("docs", None)])
    results(tmp_path, "hygiene", 1, [("docs", None)])

    summary = report(tmp_path, "mini-graph", "success", "a" * 40)
    assert "| Candidate | 2 | 1 | 3.00 |" in summary
    assert "| Full suite | 4 | 1 | 13.00 |" in summary
    assert "pytest failures outside the candidate: **0**" in summary
    assert "cases with different outcomes: **0**" in summary


def test_reader_results_count_once_when_shards_skip_or_run_the_same_cases(tmp_path):
    other_steps = ("mini-graph", "bridge-e2e", "tools")
    for step in other_steps:
        results(tmp_path, step, 1, [(step, None)])
    for step in ("bridge", "reader-browser"):
        suite = ElementTree.Element("testsuite", time="1")
        for node_id in TEST_IDS:
            filename, name = node_id.split("::")
            case = ElementTree.SubElement(suite, "testcase", classname=f"tests.{Path(filename).stem}", name=name)
            if step == "bridge" and node_id != TEST_IDS[-1]:
                ElementTree.SubElement(case, "skipped")
        ElementTree.ElementTree(suite).write(tmp_path / f"{step}.xml")

    summary = report(tmp_path, "all", "success", "a" * 40)
    assert f"| Full suite | {len(TEST_IDS) + len(other_steps)} | 0 | 5.00 |" in summary


def test_teardown_error_counts_even_when_the_test_was_skipped(tmp_path):
    for step in FULL:
        cases = [("skipped-then-errored", "skipped", "error")] if step == "bridge" else [(step, None)]
        results(tmp_path, step, 1, cases)
    results(tmp_path, "hygiene", 1, [("skipped-then-errored", "skipped")])

    summary = report(tmp_path, "docs", "success", "a" * 40)
    assert "| Candidate | 0 | 0 | 1.00 |" in summary
    assert "| Full suite | 5 | 1 | 5.00 |" in summary
    assert "pytest failures outside the candidate: **1**" in summary


@pytest.mark.parametrize("failed_step", ["mini-graph", "bridge"])
def test_shadow_report_compares_each_source_in_both_directions(tmp_path, failed_step):
    for step in ("mini-graph", "bridge"):
        results(tmp_path, step, 1, [("shared", "failure" if step == failed_step else None)])
    for step in ("hygiene", "reader-browser", "bridge-e2e", "tools"):
        results(tmp_path, step, 1, [(step, None)])

    summary = report(tmp_path, "mini-graph", "success", "a" * 40)
    assert "cases with different outcomes: **1**" in summary
    full = report(tmp_path, "all", "success", "a" * 40)
    assert "cases with different outcomes: **0**" in full


def test_full_candidate_reuses_full_results(tmp_path):
    for step in FULL:
        results(tmp_path, step, 1, [(step, "failure")])
    summary = report(tmp_path, "all", "failure", "b" * 40)
    assert "| Candidate | 5 | 5 | 5.00 |" in summary
    assert "pytest failures outside the candidate: **0**" in summary
    assert "descriptor failures outside the candidate: **0**" in summary


@pytest.mark.parametrize("scope", ["backend", "transport", "startup"])
def test_focused_candidate_compares_hygiene_and_focused_against_full(tmp_path, scope):
    results(tmp_path, "hygiene", 1, [("docs", None)])
    results(tmp_path, "focused", 2, [
        ("ordinary", "failure"), ("e2e", None), ("candidate-only", None), ("outside", "skipped"),
    ])
    results(tmp_path, "mini-graph", 4, [("graph", None)])
    results(tmp_path, "bridge", 8, [("ordinary", None), ("outside", "failure")])
    results(tmp_path, "reader-browser", 1, [("reader", None)])
    results(tmp_path, "bridge-e2e", 5, [("e2e", "failure")])
    results(tmp_path, "tools", 2, [("docs", None)])

    summary = report(tmp_path, scope, "success", "a" * 40)
    assert f"candidate `{scope}`" in summary
    assert "| Candidate | 4 | 1 | 3.00 |" in summary
    assert "| Full suite | 6 | 2 | 20.00 |" in summary
    assert "pytest failures outside the candidate: **1**" in summary
    assert "cases with different outcomes: **2**" in summary
    assert "Full minus candidate pytest step time: **17.00 s**" in summary


def test_unknown_scope_is_rejected_before_loading_reports(tmp_path):
    with pytest.raises(ValueError, match="Unknown test scope: 'future'"):
        report(tmp_path, "future", "success", "a" * 40)


def test_focused_candidate_requires_the_focused_report(tmp_path):
    for step in (*FULL, "hygiene"):
        results(tmp_path, step, 1, [(step, None)])
    with pytest.raises(FileNotFoundError, match=r"focused\.xml"):
        report(tmp_path, "backend", "success", "a" * 40)


def test_missing_report_cannot_count_as_a_success(tmp_path):
    with pytest.raises(FileNotFoundError):
        report(tmp_path, "docs", "success", "a" * 40)


def test_empty_report_cannot_count_as_a_success(tmp_path):
    results(tmp_path, "mini-graph", 0, [])
    with pytest.raises(ValueError, match="No pytest cases"):
        report(tmp_path, "all", "success", "a" * 40)
