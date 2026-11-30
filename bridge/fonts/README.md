# The cockpit's web fonts

`bridge/fonts.css` and the woff2 files here are the type the cockpit and the
tour window draw with. They ship with the checkout because a style sheet blocks
the scripts below it: while the fonts came from a CDN, a slow or unreachable
font host froze the whole page before a single script ran.

The files are Google Fonts' own woff2 bytes, cut into the same unicode-range
slices the CDN serves, so a page renders exactly as it did before. Only the
subsets the cockpit can show are kept: `latin` and `latin-ext` for every
family, plus the `japanese` slices of Plex Sans JP.

| Directory | Family | Weights | Files | Size |
| --- | --- | --- | --- | --- |
| `fraunces/` | Fraunces (serif headings) | 400, 500, 600 + italic 400 | 8 | 0.44 MB |
| `plex-mono/` | IBM Plex Mono (terminal, figures) | 400, 500, 600 | 6 | 0.05 MB |
| `plex-sans/` | IBM Plex Sans (UI) | 400, 500, 600 | 6 | 0.19 MB |
| `plex-sans-jp/` | IBM Plex Sans JP (Japanese text) | 400, 500 | 244 | 2.56 MB |

Plex Sans JP is the bulk of it: Japanese is cut into about 120 numbered slices
per weight so a page fetches only the slices its text needs. Dropping the family
and letting the OS Japanese face draw those glyphs saves 2.56 MB and 244 files,
at the cost of Japanese names and mail rendering in the system font instead of
Plex.

## Source

Fetched from the Google Fonts CSS API (`https://fonts.googleapis.com/css2`)
with a Chrome user agent on 2026-11-29, then relinked to the local files:

| Family | Google Fonts directory | gstatic version |
| --- | --- | --- |
| Fraunces | `ofl/fraunces` | v38 |
| IBM Plex Mono | `ofl/ibmplexmono` | v23 |
| IBM Plex Sans | `ofl/ibmplexsans` | v23 |
| IBM Plex Sans JP | `ofl/ibmplexsansjp` | v8 |

## Licence

All four families are licensed under the SIL Open Font License, Version 1.1.
The full licence text for each, as published in the Google Fonts repository
(`https://github.com/google/fonts/tree/main/ofl`), is in `licenses/`:

- `fraunces-OFL.txt`
- `ibmplexmono-OFL.txt`
- `ibmplexsans-OFL.txt`
- `ibmplexsansjp-OFL.txt`

The fonts are redistributed unmodified apart from Google's own subsetting; the
OFL permits this as long as the licence and copyright notice travel with them
and the fonts are not sold on their own.

## What was fetched

`manifest.json` is the record of the download: each family's CSS URL and
gstatic version, and for every file its versioned source URL, byte count and
SHA-256. It is written by the same script that writes `fonts.css`, so a review
can compare a re-fetch against it line by line.

## Regenerating

```sh
python3 tools/fetch_fonts.py .
```

It rewrites `bridge/fonts.css` and the family directories. To drop the Japanese
slices, remove `"japanese"` from the `plex-sans-jp` entry in that script; to add
a weight, add it to the family's `css2` query there.
