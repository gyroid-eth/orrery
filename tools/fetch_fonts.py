#!/usr/bin/env python3
"""Fetch the cockpit's web fonts as woff2 and write bridge/fonts.css.

The files are Google Fonts' own woff2 bytes, cut into the same unicode-range
slices the CDN serves, so self-hosting does not change a glyph. Only the
subsets the cockpit can show are kept: latin and latin-ext everywhere, and
the japanese slices of Plex Sans JP (Google labels those only by URL index).

    python3 tools/fetch_fonts.py .

Re-run after bumping a font; the licences and the source versions are recorded
in bridge/fonts/README.md.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36")

# (slug, css2 query, kept subset labels)
FAMILIES = [
    ("fraunces", "family=Fraunces:ital,opsz,wght@0,9..144,400;0,9..144,500;0,9..144,600;1,9..144,400",
     {"latin", "latin-ext"}),
    ("plex-mono", "family=IBM+Plex+Mono:wght@400;500;600", {"latin", "latin-ext"}),
    ("plex-sans", "family=IBM+Plex+Sans:wght@400;500;600", {"latin", "latin-ext"}),
    ("plex-sans-jp", "family=IBM+Plex+Sans+JP:wght@400;500",
     {"latin", "latin-ext", "japanese"}),
]

TOKEN = re.compile(r"/\*\s*([a-z0-9-]+)\s*\*/|@font-face\s*\{([^}]*)\}")


def curl(url: str) -> bytes:
    return subprocess.run(["curl", "-sS", "-A", UA, url],
                          capture_output=True, check=True).stdout


def main() -> None:
    root = Path(sys.argv[1]).resolve()
    fonts_dir = root / "bridge" / "fonts"
    rules: list[str] = []
    manifest: list[dict[str, object]] = []
    total = 0
    for slug, query, keep in FAMILIES:
        css = curl(f"https://fonts.googleapis.com/css2?{query}&display=swap").decode()
        out_dir = fonts_dir / slug
        out_dir.mkdir(parents=True, exist_ok=True)
        subset = ""
        kept = 0
        family_bytes = 0
        family_name = ""
        version = ""
        files: list[dict[str, object]] = []
        for match in TOKEN.finditer(css):
            if match.group(1):
                subset = match.group(1)
                continue
            block = match.group(2)
            family = re.search(r"font-family:\s*'([^']+)'", block).group(1)
            family_name = family
            weight = re.search(r"font-weight:\s*(\d+)", block).group(1)
            style = "italic" if "italic" in block else "normal"
            ranges = re.search(r"unicode-range:([^;]+);", block).group(1).strip()
            url = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.woff2)\)", block).group(1)
            slice_index = re.search(r"\.(\d+)\.woff2$", url)
            # Google labels the japanese slices with no comment at all, only a
            # numbered URL; everything before the first labelled block is JP.
            label = "japanese" if slice_index else (subset or "other")
            if label not in keep:
                continue
            name = f"{style}-{weight}-{label}"
            if slice_index:
                name += f"-{int(slice_index.group(1)):03d}"
            name += ".woff2"
            data = curl(url)
            (out_dir / name).write_bytes(data)
            found_version = re.search(r"/v(\d+)/", url)
            if found_version and not version:
                version = "v" + found_version.group(1)
            files.append({"path": f"fonts/{slug}/{name}", "source": url,
                          "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
            family_bytes += len(data)
            kept += 1
            total += len(data)
            rules.append(
                "@font-face {\n"
                f"  font-family: '{family}';\n"
                f"  font-style: {style};\n"
                f"  font-weight: {weight};\n"
                "  font-display: swap;\n"
                f"  src: url('fonts/{slug}/{name}') format('woff2');\n"
                f"  unicode-range: {ranges};\n"
                "}")
        manifest.append({"family": family_name, "slug": slug,
                         "css_url": f"https://fonts.googleapis.com/css2?{query}&display=swap",
                         "version": version, "files": files})
        print(f"{slug}: {kept} files, {family_bytes / 1024 / 1024:.2f} MB")

    header = """/* The cockpit's type, served from this checkout instead of a font CDN.
 *
 * These are Google Fonts' own woff2 bytes, in the same unicode-range slices the
 * CDN serves, so type renders exactly as before. A style sheet blocks the
 * scripts below it, so a slow or unreachable font host used to hold the whole
 * cockpit. Licences and the font versions are in fonts/README.md; regenerate
 * with tools/fetch_fonts.py.
 */
"""
    (root / "bridge" / "fonts.css").write_text(header + "\n".join(rules) + "\n")
    # The gstatic URLs carry the font version, so the manifest is the record of
    # exactly what was taken and when; README.md points at it.
    (fonts_dir / "manifest.json").write_text(json.dumps({
        "source": "Google Fonts CSS API (https://fonts.googleapis.com/css2)",
        "fetched": date.today().isoformat(),
        "user_agent": UA,
        "families": manifest,
    }, indent=2, ensure_ascii=False) + "\n")
    print(f"total {total / 1024 / 1024:.2f} MB, {len(rules)} @font-face rules")
    print(f"manifest: {sum(len(f['files']) for f in manifest)} files recorded")


if __name__ == "__main__":
    main()
