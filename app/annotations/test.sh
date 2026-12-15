#!/bin/bash
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/orrery-annotations.XXXXXXXX")"
trap 'rm -f "$scratch/tests" "$scratch/error"; rmdir "$scratch"' EXIT
xcrun swiftc -warnings-as-errors Annotation.swift Overlay.swift StickerCard.swift StickerReply.swift Stickers.swift Tests.swift -o "$scratch/tests"
"$scratch/tests" "$@"

command=../../scripts/orrery-annotate
"$command" screens | grep -q '"primary":true'
if printf '%s\n' '{"display":0,"seconds":0,"items":[]}' | "$command" show 2>"$scratch/error"; then
  echo "Unexpectedly displayed invalid batch" >&2
  exit 1
fi
grep -q '"status":"error"' "$scratch/error"
echo "PASS launcher and validation errors"
