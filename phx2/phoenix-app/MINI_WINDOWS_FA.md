# آزمایش محلی Mini روی Windows x64

مدل عصبی آزمایشی، پاسخ قابل اعتماد نیست. برنامه مدل همراه ندارد. فقط Mini معمولی با BPE دارای ۵۱۲ توکن و بستهٔ شخصی از آموزش خودتان پشتیبانی می‌شود. Wide و iOS در این مسیر پشتیبانی نمی‌شوند. محاسبهٔ زمان و راهنمای محلی بدون مدل در دسترس‌اند.

در PowerShell از ریشهٔ مخزن، در محیط Python 3.12 با وابستگی‌های CPU مطابق MINI_FA.md، برای یک تمرین کوتاه روی دادهٔ ساختگی اجرا کنید. مسیرهای خروجی باید تازه باشند. اگر از قبل checkpoint معتبر خودتان را دارید فقط مرحلهٔ بسته‌بندی را با مسیر آن انجام دهید.

~~~powershell
cd phx2/phoenix-model
$lab = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory $lab
python prepare_mini.py --version 3 --output "$lab/data"
python -m phoenix_model.mini --data "$lab/data" --output "$lab/run" --steps 3 --every 0 --confirm-authorized-data
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA/Phoenix"
python -m phoenix_model.desktop --trusted-run "$lab/run" --output "$env:LOCALAPPDATA/Phoenix/mini.pmb"
~~~

خروجی آخر همان SHA-256 است. آن را جدا نگه دارید. تطبیق هش فقط تغییر فایل را تشخیص می‌دهد و هویت سازنده را اثبات نمی‌کند. بسته یا هش دریافتی از دیگران را وارد نکنید. فایل ۸۸۰۱۳۲ بایت است و شامل PMB1، جدول ۲۵۴ جفت little-endian و وزن PHM1 است. ابزار فایل موجود را بازنویسی نمی‌کند.

از پوشهٔ کامل خروجی Windows برنامه را اجرا کنید یا با Flutter 3.29.3 و ابزار Desktop development with C++ در Visual Studio 2022 از پوشهٔ قبلی بسازید.

~~~powershell
cd ../phoenix-app
python tool/bootstrap_platforms.py
flutter pub get
flutter build windows --release
.\build\windows\x64\runner\Release\phoenix_app.exe
~~~

در «آزمایش Mini محلی» هش را وارد کنید، زبان را انتخاب کنید، مثلاً «سلام فونیکس» بنویسید و فقط با تأیید صریح اجرا کنید. تست دستی را با شبکهٔ قطع، هش اشتباه و فایل غایب هم انجام دهید. هیچ حساب یا Python در زمان اجرای برنامه لازم نیست. برنامه را از پوشهٔ قابل اعتماد همراه DLL خودش اجرا کنید. پرسش و هش در این صفحه ذخیره یا ارسال نمی‌شوند. برای غیرفعال کردن، صفحه را ببندید و بستهٔ شخصی را از مسیر ثابت خارج کنید.

اجرای هم‌زمان در صفحه مسدود است. خواندن، بررسی هش، BPE و FFI در isolate جداگانه انجام می‌شود. حافظهٔ ورودی و خروجی متعلق به Arena همان فراخوانی است. ورودی تک‌خطی تا ۹۶ واحد UTF-16 و ۱۲۸ توکن با پیشوند، حداکثر ۱۶ توکن تولید و ۵۱۲ بایت پاسخ مجاز است. خروجی بدون EOS، متن خراب یا دارای کنترل‌های جهت رد می‌شود. سقف ۳ ثانیه در مرز گام‌های C++ بررسی می‌شود و شامل زمان دیسک و آغاز isolate نیست. این مهلت توقف سخت فرایند نیست.

در CI تست Python روی CPU با checkpoint موقت، خروجی حریصانه را با مرجع وزن بازکوانتیزه‌شده می‌سنجد. تست Flutter با وزن مصنوعی در حافظه و پاسخ کنترل‌شده مسیر Dart و کتابخانه را بررسی می‌کند. این‌ها جای آزمایش تعاملی روی دستگاه واقعی یا سنجش کیفیت پاسخ نیستند. برای Android راهنمای MINI_ANDROID_FA.md را بخوانید.
