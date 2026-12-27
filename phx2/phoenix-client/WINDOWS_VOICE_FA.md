# آزمون اختیاری تبدیل متن به WAV در Windows

این ابزار Python برای Windows x64 مورد اعتماد است. رابط Flutter، مدل زبانی، بیدارباش و میکروفون را تغییر نمی‌دهد. هیچ نصب، دانلود، پخش یا فایل صوتی خروجی ندارد. برای بررسی محلی شبکه را قطع کنید. در پوشهٔ phoenix-client اجرا کنید.

```powershell
python -B -S -m media.windows_voice
```

فقط گزینه‌های مجاز نصب‌شده را فهرست می‌کند. اگر Microsoft David Desktop در en-US دیده شد و برای تولید بی‌صدای جملهٔ ثابت «Phoenix local audio check.» رضایت دارید، اجرا کنید.

```powershell
python -B -S -m media.windows_voice --smoke "Microsoft David Desktop" --consent
```

اگر فقط Microsoft Zira Desktop در فهرست است، نام آن را صریحاً جایگزین کنید. انتخاب خودکار وجود ندارد. کد ۳ یعنی صدای خواسته‌شده احراز نشد. کد ۲ یعنی خطا یا محیط ناسازگار. فقط پیام WAV verified موفقیت ساختاری است. CI ویندوز فقط David را درخواست می‌کند. آزمون‌های ساختگی با دستور زیر مستقل از وجود صدا اجرا می‌شوند.

```sh
python -B -S -m unittest discover -s ../phoenix-core/tests -p test_windows_voice.py -v
```

## مرز پشتیبانی

- فقط دو شناسهٔ Desktop نسخهٔ 11.0 با مشخصات Microsoft، زبان 409، مسیر موتور سیستمی و فایل‌های محلی en-US بررسی می‌شوند. انتخاب و زبان پس از SelectVoice دوباره کنترل می‌شوند. fa-IR، en-GB و زبان بدون منطقه رد می‌شوند. فهرست خالی به معنی نبود مطلق صدای Windows نیست.
- این کنترل به سلامت Windows، رجیستری و فایل‌های سیستم متکی است. تضمین منشأ رمزنگاری‌شده یا ممیزی ترافیک کل سیستم نیست. روی سیستم با موتور ناشناس استفاده نکنید. هیچ مسیر ابری یا موتور ثالث در کد انتخاب نمی‌شود.
- برای یکپارچه‌سازی، desktop_pipeline با نام دقیق و بازبین مورد اعتماد ساخته می‌شود. فقط از synthesize_voice_reply با زبان en-US و رضایت صریح استفاده کنید. بازبین داخلی آزمایش صرفاً ساختار صدای جملهٔ ثابت را بررسی می‌کند. دقت گفتار یا ایمنی معنایی را نمی‌سنجد. برای متن دیگر بازبین مستقل لازم است.
- ورودی محدود به ۱۶۰ نویسهٔ سادهٔ انگلیسی شامل حروف، عدد، فاصله و چند نشانه است. متن از stdin به کد ثابت PowerShell می‌رسد. از Speak رشته‌ای استفاده می‌شود. خروجی در حافظه تا ۲ MiB و ۳۰ ثانیه PCM تک‌کانالهٔ ۱۶ بیت محدود است. مهلت هر فرایند ۱۵ ثانیه است. اطلاعات شخصی وارد نکنید.

منابع رسمی [System.Speech و انتخاب صدا و جریان WAV](https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer?view=netframework-4.8.1) و [زبان‌ها و صداهای Windows](https://support.microsoft.com/en-us/accessibility/windows/narrator/appendix-a-supported-languages-and-voices) هستند. وجود صدا در مستندات به‌تنهایی مجوز فعال‌سازی نیست.
