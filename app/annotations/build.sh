#!/bin/bash
# Keep the helper usable in both slices of a universal ORRERY bundle.
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")"
mkdir -p target/bundle
scratch="$(mktemp -d target/bundle/build.XXXXXXXX)"
trap 'rm -f "$scratch/arm64" "$scratch/x86_64" "$scratch/orrery-annotate"; rmdir "$scratch"' EXIT
for arch in arm64 x86_64; do
  xcrun swiftc -O -target "${arch}-apple-macosx11.0" \
    -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __sticker_mask -Xlinker ../../bridge/demo_mask.js \
    Annotation.swift Overlay.swift StickerMask.swift StickerCard.swift StickerReply.swift Stickers.swift main.swift -o "$scratch/$arch"
done
xcrun lipo -create "$scratch/arm64" "$scratch/x86_64" -output "$scratch/orrery-annotate"
codesign --force --sign - "$scratch/orrery-annotate"
mv -f "$scratch/orrery-annotate" target/bundle/
