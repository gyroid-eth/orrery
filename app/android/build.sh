#!/bin/bash
# Builds out/ORRERY-Android-unsigned.apk with the SDK's own tools. The same source and version give the same bytes.
#   app/android/build.sh [VERSION]     VERSION: the release tag, such as 2026.12.30 or 2026.12.30.1
# TEST=1 also signs it with this computer's debug key: out/ORRERY-Android-test.apk, for a test only.
# With TEST=1, TEST_ID=<name> gives it another name, and TEST_CA=<pem> makes it debuggable and trusts that certificate too.
set -euo pipefail
cd "$(dirname "$0")"
APP_ID=io.github.gyroid_eth.orrery   # The app's name for Android. After a release it can never change.
[ -z "${TEST:-}" ] || APP_ID=${TEST_ID:-$APP_ID}
VERSION=${1:-dev} TOOLS=35.0.0 PLATFORM=android-35
SDK=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}
T=$SDK/build-tools/$TOOLS JAR=$SDK/platforms/$PLATFORM/android.jar
[ -x "$T/aapt2" ] && [ -f "$JAR" ] || { echo "Needs the Android SDK: sdkmanager 'build-tools;$TOOLS' 'platforms;$PLATFORM' (looked in $SDK)" >&2; exit 1; }
case $(javac -version 2>&1) in 'javac 17.'*) ;; *) echo 'Needs Java 17 (javac): another version gives other bytes.' >&2; exit 1;; esac
CODE=1
if [ "$VERSION" != dev ]; then
  [[ $VERSION =~ ^(20[0-9]{2})\.([0-9]{1,2})\.([0-9]{1,2})(\.([0-9]{1,2}))?$ ]] || { echo "Not a release tag: $VERSION" >&2; exit 1; }
  CODE=$(printf '%04d%02d%02d%02d' "$((10#${BASH_REMATCH[1]}))" "$((10#${BASH_REMATCH[2]}))" "$((10#${BASH_REMATCH[3]}))" "$((10#${BASH_REMATCH[5]:-0}))")
fi
mkdir -p out; W=$(mktemp -d "$PWD/out/work.XXXXXX"); trap 'rm -rf "$W"' EXIT
mkdir "$W/classes"; cp -R res assets AndroidManifest.xml "$W/"
F=../../bridge/fonts
cp $F/fraunces/normal-500-latin.woff2 "$W/assets/fraunces.woff2"
for n in 400 600; do cp $F/plex-sans/normal-$n-latin.woff2 "$W/assets/plex-$n.woff2"; done
FLAGS=()
if [ -n "${TEST_CA:-}" ]; then
  [ -n "${TEST:-}" ] || { echo 'TEST_CA needs TEST=1.' >&2; exit 1; }
  mkdir -p "$W/res/raw" "$W/res/xml"; openssl x509 -in "$TEST_CA" -outform DER -out "$W/res/raw/ca.der"; FLAGS=(--debug-mode)
  echo '<network-security-config><debug-overrides><trust-anchors><certificates src="system"/><certificates src="@raw/ca"/></trust-anchors></debug-overrides></network-security-config>' > "$W/res/xml/net.xml"
  python3 - "$W/AndroidManifest.xml" <<'P'
import sys
p = sys.argv[1]; s = open(p).read()
open(p, 'w').write(s.replace('<application ', '<application android:networkSecurityConfig="@xml/net" '))
P
fi
"$T/aapt2" compile --dir "$W/res" -o "$W/res.zip"
"$T/aapt2" link ${FLAGS[@]+"${FLAGS[@]}"} -I "$JAR" --manifest "$W/AndroidManifest.xml" -A "$W/assets" --java "$W" \
  --rename-manifest-package "$APP_ID" --version-code "$CODE" --version-name "$VERSION" -o "$W/base.apk" "$W/res.zip"
javac -encoding UTF-8 -Xlint:-options -Xlint:-deprecation -nowarn -source 17 -target 17 -classpath "$JAR" -d "$W/classes" src/*.java "$W/orrery/app/R.java" 2>&1 | { grep -v '^Note:' || true; }
"$T/d8" --release --min-api 31 --lib "$JAR" --output "$W" "$W"/classes/orrery/app/*.class
python3 - "$W" <<'P'
import sys, zipfile
w = sys.argv[1]
with zipfile.ZipFile(w + '/base.apk') as old, zipfile.ZipFile(w + '/fixed.apk', 'w') as new:
    files = [(i.filename, i.compress_type, old.read(i)) for i in old.infolist()]
    files.append(('classes.dex', zipfile.ZIP_DEFLATED, open(w + '/classes.dex', 'rb').read()))
    for name, how, data in sorted(files):
        info = zipfile.ZipInfo(name, (1981, 1, 1, 1, 1, 2)); info.compress_type = how; info.external_attr = 0; info.create_system = 0
        new.writestr(info, data)
P
OUT=out/ORRERY-Android-unsigned.apk
"$T/zipalign" -f 4 "$W/fixed.apk" "$OUT"
if [ -n "${TEST:-}" ]; then
  KEY=$HOME/.android/debug.keystore
  [ -f "$KEY" ] || { mkdir -p "$(dirname "$KEY")"; keytool -genkeypair -keystore "$KEY" -storepass android -keypass android \
    -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 -dname 'CN=Android Debug,O=Android,C=US' 2>/dev/null; }
  OUT=out/ORRERY-Android-test.apk
  "$T/apksigner" sign --ks "$KEY" --ks-pass pass:android --v4-signing-enabled false --out "$OUT" out/ORRERY-Android-unsigned.apk
fi
python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest(), sys.argv[1], sys.argv[2])' "$OUT" "$APP_ID $VERSION ($CODE)"
