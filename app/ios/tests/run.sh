#!/bin/bash
# Runs App/bridge.js with the relay's own reader_voice.js in WebKit on the Mac.
# No microphone, sound, window or network. Usage: tests/run.sh <telemetry checkout> [revision]
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'for f in voice.js main.swift bridge; do if [[ -f "$work/$f" ]]; then unlink "$work/$f"; fi; done; rmdir "$work"' EXIT
git -C "${1:?checkout path}" show "${2:-HEAD}:dashboard/mobile/reader_voice.js" > "$work/voice.js"
cp tests/bridge.swift "$work/main.swift"
nice -n 15 swiftc -j 2 -swift-version 5 App/Origin.swift "$work/main.swift" -o "$work/bridge"
cases=$(sed -n '/^const tests/,$s/^ async \([A-Za-z]*\)(){.*/\1/p' tests/bridge_test.js)
nice -n 15 "$work/bridge" App/bridge.js "$work/voice.js" tests/bridge_test.js $cases
