"""Compare focused and full pytest results from one CI checkout."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
import sys
from xml.etree import ElementTree

if __package__:
    from .ci_test_scope import FOCUSED
else:
    from ci_test_scope import FOCUSED


FULL = ("mini-graph", "reader-browser", "bridge", "bridge-e2e", "tools")
CANDIDATES = {
    "docs": ("hygiene",),
    "mini-graph": ("hygiene", "mini-graph"),
    **dict.fromkeys(FOCUSED, ("hygiene", "focused")),
    "all": FULL,
}


@dataclass
class Results:
    seconds: float
    executed: set[tuple[str, str]]
    failed: set[tuple[str, str]]


def collect(directory: Path, step: str) -> Results:
    root = ElementTree.parse(directory / f"{step}.xml").getroot()
    suites = list(root.iter("testsuite"))
    cases = list(root.iter("testcase"))
    if not suites or not cases:
        raise ValueError(f"No pytest cases were recorded for {step}")
    result = Results(sum(float(suite.attrib["time"]) for suite in suites), set(), set())
    for case in cases:
        failed = case.find("failure") is not None or case.find("error") is not None
        if not failed and case.find("skipped") is not None:
            continue
        key = (case.get("classname", ""), case.attrib["name"])
        result.executed.add(key)
        if failed:
            result.failed.add(key)
    return result


def combine(reports: Iterable[Results]) -> Results:
    total = Results(0.0, set(), set())
    for result in reports:
        total.seconds += result.seconds
        total.executed.update(result.executed)
        total.failed.update(result.failed)
    return total


def report(directory: Path, scope: str, descriptor: str, sha: str) -> str:
    if scope not in CANDIDATES:
        raise ValueError(f"Unknown test scope: {scope!r}")
    if descriptor not in {"success", "failure"}:
        raise ValueError("The full descriptor result was not recorded")
    selected_steps = CANDIDATES[scope]
    by_step = {step: collect(directory, step) for step in dict.fromkeys((*FULL, *selected_steps))}
    full = combine(by_step[step] for step in FULL)
    candidate = full if scope == "all" else combine(by_step[step] for step in selected_steps)
    outside = full.failed - candidate.executed
    disagreement = set()
    if scope != "all":
        # Compare separate observations before combining outcomes for the totals.
        for selected_step in selected_steps:
            selected = by_step[selected_step]
            for full_step in FULL:
                if full_step == selected_step:
                    continue
                baseline = by_step[full_step]
                disagreement.update(
                    (selected.failed ^ baseline.failed) & selected.executed & baseline.executed
                )
    descriptor_outside = int(descriptor == "failure" and scope != "all")
    return "\n".join((
        "## Shadow test comparison",
        "",
        f"Commit `{sha}` · candidate `{scope}`",
        "",
        "| Test set | Unique pytest cases executed | Failures or errors | Pytest step seconds |",
        "| --- | ---: | ---: | ---: |",
        f"| Candidate | {len(candidate.executed)} | {len(candidate.failed)} | {candidate.seconds:.2f} |",
        f"| Full suite | {len(full.executed)} | {len(full.failed)} | {full.seconds:.2f} |",
        "",
        f"Full-suite pytest failures outside the candidate: **{len(outside)}**.",
        f"Shared pytest cases with different outcomes: **{len(disagreement)}**.",
        f"Full Node descriptor check: **{descriptor}**.",
        f"Node descriptor failures outside the candidate: **{descriptor_outside}**.",
        "",
        f"Full minus candidate pytest step time: **{full.seconds - candidate.seconds:.2f} s**. "
        "This excludes setup, Node and runner queue time. Cases with only a skip do not count as executed.",
        "",
    ))


if __name__ == "__main__":
    try:
        print(report(Path(sys.argv[1]), *sys.argv[2:]))
    except (OSError, LookupError, ValueError, ElementTree.ParseError) as error:
        print(f"Shadow comparison unavailable: {error}")
        raise SystemExit(1)
