# Phoenix native client (step 12)

[پرسش آفلاین و سه مهارت محلی](OFFLINE_FA.md)

[تبدیل واحد آفلاین](UNITS_FA.md)

[نصب و چک‌لیست آلفای خصوصی Windows و Android](ALPHA_FA.md)

[راهنمای محلی فارسی و انگلیسی](GUIDE_FA.md)

[راهنمای محاسبه آفلاین و اجرای نسخه آزمایشی](TIME_FA.md)

Flutter shared source for Android, iOS and Windows. This is a functional development client, not a released app.
It implements account registration/login/status, local AES-GCM vault notes, encrypted sync with conflict checks, and
wallet claim-message/signature submission. The vault is compatible with the Python AES-GCM format (v1 read, v2 write).
Only HTTPS or loopback HTTP is permitted. Bearer tokens are in memory. Passphrases and plaintext notes are not sent to the server.

With Flutter 3.29.3 and Python 3 installed:
```sh
python tool/bootstrap_platforms.py
flutter pub get
flutter analyze
flutter test
flutter run
```
Native project folders are generated from the SDK, not hand-maintained. Build targets:
- Android: `flutter build apk --debug`
- iOS (macOS with Xcode): `flutter build ios --simulator --no-codesign`
- Windows (Windows + Visual Studio C++ tools): `flutter build windows --release`

No store publishing, code-signing, production backend, real blockchain payment or micro­phone recording is performed.
Native platform wake-word capture / background permissions, OS keystore integration, real speech/media provider linking,
wallet SDK integration, localized UI beyond Persian, accessibility/device testing, and production release signing remain.
The UI is a prototype for authenticated and local-vault operations, not a full native AI assistant.

[آزمایش اختیاری Mini در Windows](MINI_WINDOWS_FA.md)

[آزمایش اختیاری Mini در Android](MINI_ANDROID_FA.md)

[ثبت‌نام با تأیید ایمیل](SIGNUP_FA.md)

[بازیابی آفلاین خزانه](RECOVERY_FA.md)
