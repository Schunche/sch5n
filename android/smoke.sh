#!/usr/bin/env bash
# Starts the APK on a running emulator and reports how it went: whether the
# app still runs after a while, the app's log lines, and a screenshot.
# Usage: android/smoke.sh <folder with the .apk> <output folder>
set -u
apk_dir=$1
out=$2
package=io.github.schunche.sch5n
mkdir -p "$out"

adb install -r "$apk_dir"/*.apk
adb logcat -c
adb shell am start -W -n "$package/org.kivy.android.PythonActivity"
sleep 90
adb exec-out screencap -p > "$out/screen.png"
adb logcat -d > "$out/logcat.txt"

echo "::group::App log (python, SDL, crashes)"
grep -E " (python|SDL|PythonActivity|AndroidRuntime|DEBUG|libc|linker)[ :]" \
    "$out/logcat.txt" | tail -n 600
echo "::endgroup::"

# Where Python was if the app died in native code (see app/main.py). A
# debug APK lets run-as read the app's private folder.
echo "::group::Native crash stack (faulthandler)"
adb shell run-as "$package" cat files/app/native-crash.txt \
    | tee "$out/native-crash.txt"
echo "::endgroup::"

# The game's own log (latest.log.jsonl, wherever platformdirs puts it on
# Android): it says whether a frame was ever drawn.
log=$(adb shell run-as "$package" find . -name latest.log.jsonl | head -n 1 | tr -d '\r')
if [ -n "$log" ]; then
    adb shell run-as "$package" cat "$log" > "$out/game-log.jsonl"
fi
echo "::group::Game log (info and above)"
grep -v '"level": "DEBUG"' "$out/game-log.jsonl" 2> /dev/null | tail -n 200
echo "::endgroup::"

status=0
if adb shell pidof "$package" > /dev/null; then
    echo "The app is still running after 90 seconds."
else
    echo "::error::The app is not running 90 seconds after it started."
    status=1
fi
if grep -q "First frame shown" "$out/game-log.jsonl" 2> /dev/null; then
    grep -o '"message": "First frame shown[^"]*"' "$out/game-log.jsonl"
else
    echo "::error::The game never showed a frame."
    status=1
fi
exit $status
