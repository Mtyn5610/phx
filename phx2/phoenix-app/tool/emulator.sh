#!/usr/bin/env bash
# Only run on a fresh hosted Linux runner. Never target a connected device.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]] || exit 2
if [[ ! -r /dev/kvm || ! -w /dev/kvm ]]; then
  echo "::notice::No existing KVM access. Android device test skipped."
  exit 0
fi
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
image='system-images;android-33;default;x86_64'
export ANDROID_AVD_HOME="$RUNNER_TEMP/phoenix-avd"
mkdir "$ANDROID_AVD_HOME"
timeout 150 sdkmanager "$image" emulator
echo no | avdmanager create avd -n phoenixSmoke -k "$image"
emulator -avd phoenixSmoke -port 5580 -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect -memory 2048 >"$RUNNER_TEMP/avd.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
device=emulator-5580
phone() { adb -s "$device" "$@"; }
timeout 90 adb -s "$device" wait-for-device
for i in {1..80}; do
  [[ $(phone shell getprop sys.boot_completed | tr -d '\r') == 1 ]] && break
  sleep 2
done
phone shell input keyevent 82
phone shell cmd connectivity airplane-mode enable
phone shell svc wifi disable
sleep 2
phone shell settings get global airplane_mode_on | grep -q '^1'
phone shell settings get global wifi_on | grep -q '^0'
pkg=org.phoenixapp.phoenix_app
phone install build/app/outputs/flutter-apk/app-debug.apk
phone shell am start -W -n "$pkg/.MainActivity"
sleep 5
phone shell pidof "$pkg"
phone shell dumpsys meminfo "$pkg" | grep 'TOTAL PSS'
phone uninstall "$pkg"
(
  for i in {1..150}; do
    if phone shell dumpsys window | grep 'mCurrentFocus' | grep -qi documentsui; then
      sleep 1
      phone shell input keyevent BACK
      exit
    fi
    sleep 2
  done
) &
watcher=$!
timeout 300 flutter test --no-pub -d "$device" integration_test/offline_test.dart
kill "$watcher" 2>/dev/null || true
