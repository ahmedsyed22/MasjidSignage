#!/usr/bin/env bash
# Installs and pairs the Masjid Signage app on several Onn Android TV boxes over Wi-Fi.
# Edit SERVER, APK and the TVS list (ip code pin), then run:  bash install-tvs.sh
set -euo pipefail

SERVER="https://yourname.pythonanywhere.com"
APK="../app/build/outputs/apk/release/app-release.apk"
TVS=(
  "192.168.1.50 HALL-01 123456"
  "192.168.1.51 LOBBY-01 654321"
)

command -v adb >/dev/null || { echo "adb not found (install Android SDK Platform-Tools)"; exit 1; }
[ -f "$APK" ] || { echo "APK not found at $APK. Build it first: ./gradlew assembleRelease"; exit 1; }

for entry in "${TVS[@]}"; do
  read -r ip code pin <<<"$entry"
  target="$ip:5555"
  echo "=== $code at $target ==="
  adb connect "$target"
  sleep 2
  adb -s "$target" install -r "$APK"
  adb -s "$target" shell appops set com.masjid.signage SYSTEM_ALERT_WINDOW allow
  adb -s "$target" shell am start -n com.masjid.signage/.MainActivity \
    --es server_url "$SERVER" --es screen_code "$code" --es pin "$pin"
done
