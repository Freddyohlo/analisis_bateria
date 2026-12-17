#!/usr/bin/env bash
# Compila el APK sin Gradle: aapt2 + javac + d8 + zipalign + apksigner.
set -euo pipefail
cd "$(dirname "$0")"

export JAVA_HOME="${JAVA_HOME:-$HOME/opt/jdk17}"
export PATH="$JAVA_HOME/bin:$PATH"
SDK="${ANDROID_SDK:-$HOME/opt/android-sdk}"
BT="$SDK/build-tools/34.0.0"
JAR="$SDK/platforms/android-33/android.jar"
OUT=build

rm -rf "$OUT"
mkdir -p "$OUT/classes" "$OUT/dex"

echo "== 1/5 manifiesto y recursos =="
"$BT/aapt2" link -o "$OUT/base.apk" -I "$JAR" --manifest AndroidManifest.xml \
  --min-sdk-version 24 --target-sdk-version 30

echo "== 2/5 compilando Java =="
find java -name '*.java' > "$OUT/sources.txt"
javac -nowarn -source 1.8 -target 1.8 -classpath "$JAR" -d "$OUT/classes" @"$OUT/sources.txt"

echo "== 3/5 dex =="
"$BT/d8" --lib "$JAR" --min-api 24 --output "$OUT/dex" \
  $(find "$OUT/classes" -name '*.class')

python3 - "$OUT" <<'PY'
import os, shutil, sys, zipfile
out = sys.argv[1]
shutil.copy(os.path.join(out, "base.apk"), os.path.join(out, "app-unsigned.apk"))
with zipfile.ZipFile(os.path.join(out, "app-unsigned.apk"), "a") as z:
    z.write(os.path.join(out, "dex", "classes.dex"), "classes.dex")
PY

echo "== 4/5 alineando =="
"$BT/zipalign" -f -p 4 "$OUT/app-unsigned.apk" "$OUT/app-aligned.apk"

echo "== 5/5 firmando =="
# La llave vive en el proyecto para que las actualizaciones del APK
# mantengan la misma firma (Android rechaza una firma distinta).
KS="$(cd "$(dirname "$0")" && pwd)/debug.keystore"
[ -f "$KS" ] || KS="$HOME/opt/debug.keystore"
if [ ! -f "$KS" ]; then
  keytool -genkeypair -keystore "$KS" -storepass android -alias androiddebugkey \
    -keypass android -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
fi
"$BT/apksigner" sign --ks "$KS" --ks-pass pass:android --key-pass pass:android \
  --out LectorBateria.apk "$OUT/app-aligned.apk"

"$BT/apksigner" verify --print-certs LectorBateria.apk | head -3
echo
ls -lh LectorBateria.apk
