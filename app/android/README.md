# ORRERY for Android

A thin frame around the phone page, with no library and no Gradle. For its use, see [the guide](../../docs/en/android.md).

| File | What it does |
| --- | --- |
| `src/Main.java` | Shows the page; attachments, downloads, outside links, the bars' colors |
| `src/Talk.java` | Keeps a voice conversation going while the screen is off |
| `src/Setup.java`, `assets/setup.*` | The first screen, and why the computer does not answer |
| `src/Push.java`, `src/Seal.java`, `assets/push.js` | Web Push for the page's own bell |
| `src/News.java` | Looks for a newer release once a day |

The app finds the page's voice buttons by their titles: `Converse`, `Start voice` and `Continue voice`. Renaming one stops conversations when the screen turns off, also in apps that are already installed. The same goes for the names of earphones that the page looks for (`Bluetooth headset`): without them, a conversation goes on through the loudspeaker when they are gone.

## Build

You need Java 17, Python 3 and the Android SDK (`sdkmanager 'build-tools;35.0.0' 'platforms;android-35'`).

```sh
app/android/build.sh 2026.12.30          # out/ORRERY-Android-unsigned.apk
TEST=1 app/android/build.sh              # out/ORRERY-Android-test.apk, signed with this computer's debug key
```

The same source and tag give the same bytes. To check a release, build its tag and compare everything except the signature: `apksigner` leaves the files inside unchanged. `APP_ID` in `build.sh` is the app's name for Android. It can never change after the first release.

## Release

CI builds the unsigned APK for each release tag. The signing key stays with the owner, outside this repository and GitHub. On a Mac that holds it, sign with one line:

```sh
ORRERY_ANDROID_KEY=<key file> app/android/sign.sh 2026.12.30
```

It asks for the password on the screen, checks that the key is the same as before, and prints the line that publishes the file as `ORRERY-Android.apk`. The app looks for that name to tell people about a new version.

The first release prints a fingerprint. **Before you publish it, commit it as `app/android/signer.sha256`**, and pull it on every Mac that signs. Without this file `sign.sh` cannot notice a wrong key. A lost key cannot be replaced: phones would refuse every later version.

### Try the signing on a Mac, without the real key

```sh
brew install gh && brew install --cask temurin@17 android-commandlinetools   # once
sdkmanager "build-tools;35.0.0"                                              # once
keytool -genkeypair -keystore /tmp/sample.p12 -alias orrery -keyalg RSA -keysize 4096 -validity 10000 -dname CN=Sample
ORRERY_ANDROID_KEY=/tmp/sample.p12 app/android/sign.sh <unsigned APK>
```

Expect `The first release.` and `Ready:`. Then delete `ORRERY-Android.apk` and `/tmp/sample.p12`. On each Mac, the same steps should give the same result.
