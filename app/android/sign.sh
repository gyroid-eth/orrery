#!/bin/bash
# Signs a release on the owner's Mac. The same line works on each Mac that holds the key:
#   ORRERY_ANDROID_KEY=<key file> app/android/sign.sh 2026.12.30
# It takes the unsigned APK that CI built for that tag (or the APK file given instead of a tag), asks for the
# password on the screen, and leaves ORRERY-Android.apk here. The password is never an argument, a variable or a file.
# signer.sha256 holds the fingerprint of the first release's key. An APK signed by another key is removed,
# because phones refuse it as an update.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); repo=gyroid-eth/orrery; out=ORRERY-Android.apk; known=$here/signer.sha256
stop(){ echo "$*" >&2; exit 1; }
[ $# = 1 ] || stop "usage: ORRERY_ANDROID_KEY=<key file> $0 <release tag or unsigned APK>"
key=${ORRERY_ANDROID_KEY:-}
[ -n "$key" ] || stop 'Say where the key is: ORRERY_ANDROID_KEY=<key file>'
[ -f "$key" ] || stop "No key file at $key"
tool=
for sdk in "${ANDROID_HOME:-}" "${ANDROID_SDK_ROOT:-}" "$HOME/Library/Android/sdk" "$HOME/Android/Sdk" /opt/homebrew/share/android-commandlinetools /usr/local/share/android-commandlinetools; do
  [ -n "$sdk" ] && [ -x "$sdk/build-tools/35.0.0/apksigner" ] && { tool=$sdk/build-tools/35.0.0; break; }
done
[ -n "$tool" ] || stop 'apksigner is missing. Install it once:
  brew install --cask android-commandlinetools
  sdkmanager "build-tools;35.0.0"'
java -version >/dev/null 2>&1 || stop 'Java is missing. Install it once:
  brew install --cask temurin@17'
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
if [ -f "$1" ]; then cp "$1" "$work/unsigned.apk"
else
  [[ $1 =~ ^20[0-9]{2}(\.[0-9]{1,2}){2,3}$ ]] || stop "Neither a file nor a release tag: $1"
  command -v gh >/dev/null || stop 'gh is missing. Install it once: brew install gh, then gh auth login'
  run=$(gh run list --repo $repo --workflow mac-app.yml --branch "$1" --event push --limit 1 --json databaseId --jq '.[0].databaseId // empty')
  [ -n "$run" ] || stop "No build for the tag $1 on GitHub."
  gh run download "$run" --repo $repo --name ORRERY-Android-unsigned --dir "$work" || stop "The build for $1 has no Android APK. Is it finished?"
  mv "$work/ORRERY-Android-unsigned.apk" "$work/unsigned.apk"
fi
"$tool/aapt2" dump badging "$work/unsigned.apk" | sed -n "s/^package: //p" | cut -d' ' -f1-3
[ ! -e "$out" ] || stop "$out is already here. Move it away first."
"$tool/apksigner" sign --ks "$key" --v4-signing-enabled false --out "$work/$out" "$work/unsigned.apk" 2> "$work/error" || {
  grep -m1 -iE "password|exception" "$work/error" >&2 || true; stop "Not signed. Was the password right?"; }
print=$("$tool/apksigner" verify --print-certs "$work/$out" | sed -n 's/.*certificate SHA-256 digest: //p')
[ "$(wc -w <<< "$print")" -eq 1 ] || stop 'The signature could not be checked.'
if [ -f "$known" ]; then
  [ "$print" = "$(tr -d ' \n' < "$known")" ] || stop "Another key than before: $print
Phones could not update. Nothing was kept."
  echo "Same key as before."
else
  echo "The first release. Keep this fingerprint in the repository, so that the next release is checked against it:"
  echo "  echo $print > app/android/signer.sha256"
fi
mv "$work/$out" "$out"
echo "Ready: $PWD/$out"
[ -f "$1" ] || echo "To publish it: gh release upload $1 $out --repo $repo"
