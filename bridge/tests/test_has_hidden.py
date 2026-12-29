"""A `:has()` that tests `[hidden]` stalls typing: see hidden_mirror.js."""
import re
from pathlib import Path

BRIDGE = Path(__file__).resolve().parents[1]


def has_arguments(css):
    for found in re.finditer(r":has\(", css):
        end, depth = found.end(), 1
        while depth:
            depth += {"(": 1, ")": -1}.get(css[end], 0)
            end += 1
        yield css[found.end():end - 1]


def stylesheets():
    for path in sorted(BRIDGE.glob("*.css")):
        yield path.name, path.read_text()
    for path in sorted(BRIDGE.glob("*.html")):
        yield path.name, "".join(re.findall(r"<style[^>]*>(.*?)</style>", path.read_text(), re.S))


def test_no_has_argument_tests_hidden():
    assert [(name, inner) for name, css in stylesheets()
            for inner in has_arguments(re.sub(r"/\*.*?\*/", "", css, flags=re.S)) if "[hidden" in inner] == []


def test_every_part_has_its_own_mark_and_is_mirrored():
    """A rule on an element the script does not copy onto never matches. A mark that parts share is slow:
    showing one of them makes WebKit try the rules of all of them on the whole page."""
    script = (BRIDGE / "hidden_mirror.js").read_text()
    marks = {name: set(selectors.split(",")) for name, selectors
             in re.findall(r"(\w+):'([^']+)'", re.search(r"MARKS=Object\.entries\(\{(.*?)\}\)", script, re.S)[1])}
    wrong, used = [], set()
    for name, css in stylesheets():
        for inner in has_arguments(re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
            inner = re.sub(r":is\([^()]*\)", "", re.sub(r":not\((\[data-off[\w-]*\])\)", r"\1", inner))
            for compound in re.split(r"[\s>+~,]+", inner):
                for mark in re.findall(r"\[data-off([\w-]*)\]", compound):
                    simple = set(re.findall(r"^[a-z]+|[.#][\w-]+|\[[^\]]+\]", compound.split("[data-off")[0]))
                    used.add(mark[1:])
                    if not simple & marks.get(mark[1:], set()):
                        wrong.append((name, compound))
    assert wrong == []
    assert used == set(marks)
