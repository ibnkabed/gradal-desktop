# In the emulator's job (.github/workflows/android.yml): the app beside a real sync server, once per language.
mkdir -p out
failed=0
adb shell settings put system screen_off_timeout 1800000
adb shell settings put global hide_error_dialogs 1
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
adb install -r android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell pm grant com.ibnkabed.gradalscan android.permission.CAMERA
# The app talks over the Wi-Fi itself, and the emulator's Wi-Fi sometimes starts with no way out: wait for one that works.
wifi_works() { adb shell dumpsys connectivity | grep -E "NetworkAgentInfo.*WIFI" | grep -E "[&: ]VALIDATED" -q; }
for try in 1 2 3; do
  for _ in $(seq 20); do wifi_works && break 2; sleep 2; done
  echo "the emulator's Wi-Fi has no way out: turning it off and on ($try)"
  adb shell svc wifi disable; sleep 3; adb shell svc wifi enable
done
wifi_works && echo "Wi-Fi works" || { echo "the emulator's Wi-Fi never worked: testing over its other network"; adb shell svc wifi disable; sleep 3; }
for lang in ar en; do
  python tools/phone_check.py serve $lang out/$lang > out/$lang-server.log 2>&1 &
  server=$!
  for _ in $(seq 240); do [ -f out/$lang/case.json ] && break; sleep 1; done
  cat out/$lang-server.log
  adb logcat -c
  adb shell am instrument -w com.ibnkabed.gradalscan.test/androidx.test.runner.AndroidJUnitRunner | tee out/$lang-test.log
  grep -q "^OK (" out/$lang-test.log || failed=1
  adb logcat -d -t 1500 > out/$lang-logcat.log
  adb pull /sdcard/Android/data/com.ibnkabed.gradalscan/files/screens out/$lang-screens
  adb shell rm -r /sdcard/Android/data/com.ibnkabed.gradalscan/files/screens
  python tools/phone_check.py check out/$lang || failed=1
  kill $server
  sleep 2
done
exit $failed
