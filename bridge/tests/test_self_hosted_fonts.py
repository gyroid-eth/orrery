"""The cockpit's type ships with the checkout instead of a font CDN.

Why this file exists: a `<link rel="stylesheet">` blocks the scripts below it,
so while the fonts came from Google the whole page waited on that host (a hung
font CDN left the cockpit on readyState "loading" with no script run at all —
the demo-mode browser test failed that way on CI).

What is pinned here:
- neither page nor the sheet names an external font host;
- every @font-face url resolves to a bundled file that the backend serves;
- the families and weights the pages use are the ones declared;
- the OFL licence text and the source/version record travel with them.
"""
from __future__ import annotations

import asyncio
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))

from test_static_assets import private_app  # noqa: E402  (shared private-app fixture)

FONTS_CSS = BRIDGE / "fonts.css"
FONT_DIR = BRIDGE / "fonts"

FACES = re.compile(r"@font-face\s*\{([^}]*)\}", re.S)


def faces() -> list[dict[str, str]]:
    css = FONTS_CSS.read_text(encoding="utf-8")
    out = []
    for block in FACES.findall(css):
        out.append({
            "family": re.search(r"font-family:\s*'([^']+)'", block).group(1),
            "weight": re.search(r"font-weight:\s*(\d+)", block).group(1),
            "style": "italic" if "font-style: italic" in block else "normal",
            "url": re.search(r"url\('([^']+)'\)", block).group(1),
            "display": re.search(r"font-display:\s*(\w+)", block).group(1),
            "range": re.search(r"unicode-range:\s*([^;]+);", block).group(1).strip(),
        })
    return out


class LocalAssets(HTMLParser):
    """Every link the page asks for, so a leftover CDN link cannot hide."""

    def __init__(self):
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in ("link", "script", "img", "iframe"):
            return
        values = dict(attrs)
        url = values.get("src") or values.get("href") or ""
        if url:
            self.urls.append(url)


REPO = BRIDGE.parent
FONT_HOSTS = ("fonts.googleapis.com", "fonts.gstatic.com", "fonts.bunny.net",
              "use.typekit", "cdn.jsdelivr.net", "fonts.cdnfonts.com")


def shipped_pages() -> list[Path]:
    """Every .html this repo ships: the backend's pages, the Tauri frontend and
    the checkout's own landing page. A page nobody links to still ships."""
    pages = [p for p in (BRIDGE.rglob("*.html")) if "vendor" not in p.parts]
    pages += [p for p in (REPO / "app").rglob("*.html") if "node_modules" not in p.parts]
    pages += list(REPO.glob("*.html"))
    return sorted(set(pages), key=str)


def test_no_shipped_page_reads_an_external_font_host():
    pages = shipped_pages()
    assert (BRIDGE / "cockpit.html") in pages and (BRIDGE / "tour.html") in pages
    assert (REPO / "app" / "src" / "index.html") in pages
    assert (REPO / "index.html") in pages
    for page in pages:
        text = page.read_text(encoding="utf-8")
        for host in FONT_HOSTS:
            assert host not in text, (page.relative_to(REPO), host)
        parsed = LocalAssets()
        parsed.feed(text)
        assert [url for url in parsed.urls if url.startswith(("http://", "https://", "//"))] == [], page


def test_every_local_style_sheet_a_page_links_exists():
    import orrery_backend

    for page in shipped_pages():
        text = page.read_text(encoding="utf-8")
        for href in re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"', text):
            assert not href.startswith(("http://", "https://", "//")), (page, href)
            if page == BRIDGE / "cockpit.html" and href == "/telemetry/static/network_graph.css":
                assert "network_graph.css" in orrery_backend.TELEMETRY_STATIC_FILES
                continue
            # A root-absolute href is served by the backend from bridge/ (the
            # sticker window's page lives under app/ but loads from the backend).
            target = ((BRIDGE / href.lstrip("/")) if href.startswith("/") and page != BRIDGE / "cockpit.html"
                      else (page.parent / href)).resolve()
            assert target.is_file(), (page.relative_to(REPO), href)


def test_the_pages_that_can_reach_the_bundle_link_it():
    # The backend's pages and the checkout's landing page sit beside bridge/, so
    # they take the bundled sheet; the Tauri splash is bundled from app/src and
    # cannot see bridge/, so it keeps the OS faces (and must not name a font CDN).
    for name in ("cockpit.html", "tour.html"):
        assert 'href="fonts.css"' in (BRIDGE / name).read_text(encoding="utf-8"), name
    assert 'href="bridge/fonts.css"' in (REPO / "index.html").read_text(encoding="utf-8")
    splash = (REPO / "app" / "src" / "index.html").read_text(encoding="utf-8")
    assert "fonts.css" not in splash
    styles = (REPO / "app" / "src" / "styles.css").read_text(encoding="utf-8")
    assert "SFMono-Regular" in styles and "Georgia" in styles


def test_the_sheet_names_no_external_url():
    css = FONTS_CSS.read_text(encoding="utf-8")
    assert "https://" not in css and "//fonts." not in css
    assert all(face["display"] == "swap" for face in faces())


def test_every_face_is_a_bundled_file():
    bundled = sorted(p.relative_to(BRIDGE).as_posix() for p in FONT_DIR.rglob("*.woff2"))
    declared = sorted(face["url"] for face in faces())
    assert declared == bundled
    for rel in declared:
        path = BRIDGE / rel
        assert path.is_file() and path.stat().st_size > 0, rel
        assert path.read_bytes()[:4] == b"wOF2", rel


def test_the_declared_families_and_weights_cover_the_pages():
    faces_seen = {(face["family"], face["style"], face["weight"]) for face in faces()}
    for family in ("Fraunces", "IBM Plex Mono", "IBM Plex Sans", "IBM Plex Sans JP"):
        assert any(name == family for name, _, _ in faces_seen), family
    assert ("Fraunces", "normal", "600") in faces_seen
    assert ("Fraunces", "italic", "400") in faces_seen
    assert ("IBM Plex Mono", "normal", "600") in faces_seen
    assert ("IBM Plex Sans JP", "normal", "500") in faces_seen
    # The stacks the pages use must name exactly these families.
    cockpit = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")
    for stack in ("--serif:'Fraunces'", "--mono:'IBM Plex Mono'", "--rail-sans:'IBM Plex Sans','IBM Plex Sans JP'"):
        assert stack in cockpit, stack


def test_every_face_is_served_by_the_private_app(monkeypatch, tmp_path):
    declared = sorted(face["url"] for face in faces())

    async def scenario():
        async with private_app(monkeypatch, tmp_path) as (ob, client, base):
            assert "/fonts.css" in ob.PUBLIC_FILES
            async with client.get(base + "/fonts.css") as response:
                assert response.status == 200
                assert response.headers["Cache-Control"] == "no-cache"
            for rel in declared:
                assert "/" + rel in ob.PUBLIC_FILES, rel
                async with client.get(base + "/" + rel) as response:
                    assert response.status == 200, rel
                    body = await response.read()
                    assert body == (BRIDGE / rel).read_bytes(), rel
                    assert len(body) > 0

    asyncio.run(scenario())


def test_the_manifest_records_every_file_and_its_source():
    import hashlib
    import json

    manifest = json.loads((FONT_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source"].startswith("Google Fonts CSS API")
    recorded = {}
    for family in manifest["families"]:
        assert re.fullmatch(r"v\d+", family["version"]), family
        assert family["css_url"].startswith("https://fonts.googleapis.com/css2?")
        for entry in family["files"]:
            recorded[entry["path"]] = entry
    bundled = {p.relative_to(BRIDGE).as_posix(): p for p in FONT_DIR.rglob("*.woff2")}
    assert set(recorded) == set(bundled)
    for rel, entry in recorded.items():
        assert f"/{family_version(entry['source'])}/" in entry["source"], entry
        data = (BRIDGE / rel).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], rel
        assert len(data) == entry["bytes"], rel


def family_version(url: str) -> str:
    found = re.search(r"/v(\d+)/", url)
    assert found, url
    return found.group(0).strip("/")


def test_licences_and_provenance_travel_with_the_files():
    licences = sorted(p.name for p in (FONT_DIR / "licenses").glob("*-OFL.txt"))
    assert licences == ["fraunces-OFL.txt", "ibmplexmono-OFL.txt",
                        "ibmplexsans-OFL.txt", "ibmplexsansjp-OFL.txt"]
    for name in licences:
        text = (FONT_DIR / "licenses" / name).read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE" in text and "Version 1.1" in text, name
    readme = (FONT_DIR / "README.md").read_text(encoding="utf-8")
    for version in ("v38", "v23", "v8"):
        assert version in readme
    assert "tools/fetch_fonts.py" in readme
    credits = (BRIDGE.parent / "CREDITS.md").read_text(encoding="utf-8")
    assert "## Typefaces" in credits and "SIL OFL 1.1" in credits
