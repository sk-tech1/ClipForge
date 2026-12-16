#!/usr/bin/env bash
# Build ClipForge.apk with the Android SDK command-line tools only.
# No Gradle, no downloads. Requires: JDK 17+, Android SDK build-tools 34
# and platform android-34. Set ANDROID_HOME or keep the SDK at
# ~/workspace/android-sdk.
set -euo pipefail
cd "$(dirname "$0")"
SDK="${ANDROID_HOME:-$HOME/workspace/android-sdk}"
BT="$SDK/build-tools/34.0.0"
JAR="$SDK/platforms/android-34/android.jar"
OUT="${1:-$HOME/workspace/your_files/ClipForge.apk}"
WORK="build"
rm -rf "$WORK"
mkdir -p "$WORK/res" "$WORK/classes" "$WORK/dex" "$(dirname "$OUT")"

# Bundled Vosk speech models (English + Hindi/Roman Urdu) so
# auto-captions never depend on a model download. Fetched once into
# android/models/ (gitignored, ~82 MB) and staged as assets/models/.
mkdir -p models "$WORK/assets/models"
cp -r app/src/main/assets/* "$WORK/assets/"
for m in vosk-model-small-en-us-0.15 vosk-model-small-hi-0.22; do
  if [ ! -f "models/$m.zip" ]; then
    curl -fL -o "models/$m.zip" "https://alphacephei.com/vosk/models/$m.zip"
  fi
  cp "models/$m.zip" "$WORK/assets/models/"
done

# Resources + manifest (app name ClipForge, adaptive icon, splash theme)
"$BT/aapt2" compile --dir app/src/main/res -o "$WORK/res/res.zip"
"$BT/aapt2" link -o "$WORK/unsigned.apk" \
  -I "$JAR" \
  --manifest app/src/main/AndroidManifest.xml \
  -A "$WORK/assets" \
  --min-sdk-version 26 --target-sdk-version 34 \
  --version-code 15 --version-name 0.9.0 \
  "$WORK/res/res.zip"

# Java -> dex
find app/src/main/java -name '*.java' > "$WORK/sources.txt"
javac -encoding UTF-8 --release 8 -g:none -classpath "$JAR:libs/vosk-classes.jar:libs/jna-classes.jar" -d "$WORK/classes" @"$WORK/sources.txt"
mapfile -t CLASSES < <(find "$WORK/classes" -name '*.class')
"$BT/d8" --lib "$JAR" --min-api 26 --output "$WORK/dex" "${CLASSES[@]}" libs/vosk-classes.jar libs/jna-classes.jar

# Add dex + native libs (Vosk speech recognition, arm64 + armv7), align, sign (debug key, generated once and kept out of git)
cd "$WORK/dex" && zip -q ../unsigned.apk classes.dex && cd ../..
mkdir -p "$WORK/lib"
cp -r jniLibs/* "$WORK/lib/"
cd "$WORK" && zip -q unsigned.apk lib/arm64-v8a/libvosk.so lib/arm64-v8a/libjnidispatch.so lib/armeabi-v7a/libvosk.so lib/armeabi-v7a/libjnidispatch.so && cd ..
"$BT/zipalign" -f 4 "$WORK/unsigned.apk" "$WORK/aligned.apk"
KEYSTORE="debug.keystore"
if [ ! -f "$KEYSTORE" ]; then
  keytool -genkeypair -keystore "$KEYSTORE" -storepass android -keypass android \
    -alias clipforge -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=ClipForge, O=ClipForge, C=PK" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks "$KEYSTORE" --ks-pass pass:android \
  --key-pass pass:android --out "$OUT" "$WORK/aligned.apk"
"$BT/apksigner" verify --verbose "$OUT"
"$BT/aapt2" dump badging "$OUT" | head -5
echo "APK ready: $OUT"
