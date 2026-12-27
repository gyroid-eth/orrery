#!/bin/bash
# The parts that need no phone: opening a notification, and comparing versions.
set -euo pipefail
cd "$(dirname "$0")"; jar=${ANDROID_HOME:-$HOME/Android/Sdk}/platforms/android-35/android.jar
out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
javac -encoding UTF-8 -nowarn -d "$out" -cp "$jar" src/Seal.java src/News.java src/Computers.java test/orrery/app/Check.java 2>&1 | { grep -v '^Note:' || true; }
java -cp "$out:$jar" orrery.app.Check
