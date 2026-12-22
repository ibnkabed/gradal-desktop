# In the emulator's job (.github/workflows/android.yml): the app beside a real sync server, once per language.
mkdir -p out
failed=0
adb shell settings put system screen_off_timeout 1800000
adb shell settings put global hide_error_dialogs 1
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
adb install -r android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell pm grant com.ibnkabed.gradalscan android.permission.CAMERA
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
