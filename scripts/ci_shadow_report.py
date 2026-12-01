"""Compare focused and full pytest results from one CI checkout."""

from dataclasses import dataclass
from pathlib import Path
import sys
from xml.etree import ElementTree


FULL = ("mini-graph", "bridge", "bridge-e2e", "tools")
CANDIDATES = {
    "docs": ("hygiene",),
    "mini-graph": ("hygiene", "mini-graph"),
    "all": FULL,
}


@dataclass
class Results:
    seconds: float
    executed: set[tuple[str, str]]
    failed: set[tuple[str, str]]


def collect(directory: Path, steps: tuple[str, ...]) -> Results:
    result = Results(0.0, set(), set())
    for step in steps:
        root = ElementTree.parse(directory / f"{step}.xml").getroot()
        suites = list(root.iter("testsuite"))
        cases = list(root.iter("testcase"))
        if not suites or not cases:
            raise ValueError(f"No pytest cases were recorded for {step}")
        result.seconds += sum(float(suite.attrib["time"]) for suite in suites)
        for case in cases:
            if case.find("skipped") is not None:
                continue
            key = (case.get("classname", ""), case.attrib["name"])
            result.executed.add(key)
            if case.find("failure") is not None or case.find("error") is not None:
                result.failed.add(key)
    return result


def report(directory: Path, scope: str, descriptor: str, sha: str) -> str:
    if descriptor not in {"success", "failure"}:
        raise ValueError("The full descriptor result was not recorded")
    full = collect(directory, FULL)
    candidate = full if scope == "all" else collect(directory, CANDIDATES[scope])
    outside = full.failed - candidate.executed
    disagreement = (full.failed ^ candidate.failed) & full.executed & candidate.executed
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
        "This excludes setup, Node and runner queue time. Skipped cases do not count as executed.",
        "",
    ))


if __name__ == "__main__":
    try:
        print(report(Path(sys.argv[1]), *sys.argv[2:]))
    except (OSError, LookupError, ValueError, ElementTree.ParseError) as error:
        print(f"Shadow comparison unavailable: {error}")
        raise SystemExit(1)
