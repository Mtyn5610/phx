# اجرای محلی Phoenix Mini

از ریشهٔ همین شاخه با Python 3.12 اجرا کنید. برای دو مهارت قطعی به نصب بسته، حساب، کلید، مدل، اینترنت یا خزانه نیاز ندارید. فرمان بدون زیر‌دستور mini همچنان کلاینت قدیمی دارای خزانه را باز می‌کند.

## ویندوز

در PowerShell یا CMD اجرا کنید. اگر فقط دستور python در دسترس است، آن را جایگزین py -3.12 کنید.

~~~powershell
py -3.12 -B -S phx2/phoenix-client/main_client.py mini work
~~~

این دو سطر را وارد کنید و روی خط خالی Enter بزنید.

~~~text
۰۸:۳۰ تا ۱۲:۰۰
13:00 to 17:15
~~~

~~~json
{"source": "deterministic", "skill": "workday", "rows": 2, "answer": "7:45"}
~~~

فایل workday.cmd کنار کلاینت همین فرمان را برای دوبارکلیک اجرا می‌کند و به Python Launcher نیاز دارد. اجرای مستقیم روی ویندوز و موبایل هنوز تأیید نشده است. در PowerShell قدیمی برای ارقام فارسی از ورود تعاملی استفاده کنید چون لوله ممکن است کاراکترها را تبدیل کند.

## نمونه‌های قابل کپی در Bash

~~~sh
printf '۰۸:۳۰ تا ۱۲:۰۰\n13:00 to 17:15\n' | python -B -S phx2/phoenix-client/main_client.py mini work
printf '٣:٣٠\n۰:۴۵\n1:00\n' | python -B -S phx2/phoenix-client/main_client.py mini کارکرد
printf '۱:۴۵ + ۲:۳۰\n' | python -B -S phx2/phoenix-client/main_client.py mini جمع
printf '08:00-12:00\n11:59-14:00\n' | python -B -S phx2/phoenix-client/main_client.py mini work
~~~

سه جواب اول به ترتیب 7:45 و 5:15 و 4:15 هستند. نمونهٔ چهارم هم‌پوشانی دارد.

~~~json
{"source": "unavailable", "answer": null, "error": "overlap_or_order", "row": 2}
~~~

- work یا کارکرد تا ۳۲ سطر مدت H:MM یا تا ۳۲ بازهٔ مرتب در یک روز را می‌پذیرد. قالب‌ها را ترکیب نکنید. جداکنندهٔ بازه می‌تواند خط تیره، تا یا to باشد. فاصلهٔ بین دو بازه جزو کارکرد نیست. پایان 24:00 مجاز است. شیفت شبانه، بازهٔ صفر، تداخل و مجموع بیش از ۲۴ ساعت رد می‌شود. این محاسبه زمان تقویمی یا دستمزد را محاسبه نمی‌کند.
- sum یا جمع برای یک عبارت با + است. همان ابزار duration.py حداکثر ۳۲ مدت را حتی بالای ۲۴ ساعت جمع می‌کند. سقف ورودی این حالت ۵۱۲ بایت است.
- ورودی UTF-8 است. ارقام فارسی، عربی و لاتین پذیرفته می‌شوند. در پایانه یک خط خالی پایان درخواست است. در فایل یا لوله سطر خالی داخلی خطاست. سقف کل ۴۰۹۶ بایت است. کد خروج موفق صفر و خطا ۲ است. شماره سطر از ۱ شروع می‌شود. invalid_row به معنی قالب نادرست و mixed_formats به معنی ترکیب بازه با مدت است. هنگام خطا جمع ناقص یا متن ورودی برگردانده نمی‌شود.

## پرسش آزمایشی از Mini V3 روی CPU

این مسیر اختیاری است. به محیط دارای بسته‌های نسخه‌بندی‌شده در phoenix-model/requirements.txt با PyTorch مخصوص CPU و checkpoint محلی مورداعتماد نیاز دارد. اگر محیط آماده نیست، دو مهارت بالا جداگانه کار می‌کنند. از ریشهٔ مخزن با همان پایتونی که بسته‌ها را دارد اجرا کنید. در PowerShell از پوشه‌های تازه استفاده کنید تا اجرای قبلی بازنویسی نشود.

~~~powershell
cd phx2/phoenix-model
New-Item -ItemType Directory -Force data,runs
python prepare_mini.py --version 3 --output data/local-v3
python -m phoenix_model.mini --data data/local-v3 --output runs/local-v3 --steps 200 --seed 42 --objective token --confirm-authorized-data
python ../phoenix-client/main_client.py mini ask --run runs/local-v3 --language fa --confirm-experimental
~~~

مثلاً «سلام» را وارد کنید و با خط خالی پایان دهید. برای انگلیسی از --language en استفاده کنید. وزن‌ها فقط محلی هستند. مثال نمایش برای انتخاب مدل یا امتیازدهی مستقل به کار نمی‌رود. این فرمان در صورت نبود بسته یا checkpoint معتبر خطای mini_unavailable می‌دهد. بدون تأیید یا مسیر، خطای trusted_run_and_consent_required می‌گیرید.

هر درخواست یک نوبت است. پاسخ experimental_mini حداکثر ۱۶ توکن دارد و ممکن است کاملاً نادرست باشد. خروجی نامعتبر یا ناتمام با unavailable و answer برابر null بازمی‌گردد. تکمیل پاسخ تضمین درستی نیست. در ارزیابی قبلی V3 فقط ۱ پاسخ از ۸۴ مورد درست بود. برای محاسبه از work یا sum استفاده کنید. هیچ مسیری در این حالت متن را به سرور یا خزانه نمی‌فرستد و کد تولیدی اجرا نمی‌شود.
