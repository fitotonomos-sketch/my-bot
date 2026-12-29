# Soroush Plus Backup — Render + Supabase

نسخه اصلی پروژه پشتیبان‌گیری چندحسابی سروش‌پلاس. رابط Mini App فقط شماره و کد ورود را دریافت می‌کند؛ بک‌اند با کلاینت کاربری SPlusthon به حساب شخصی متصل می‌شود و مخاطبین و ۱۰۰ پیام آخر هر گفت‌وگوی خصوصی را در Supabase ذخیره می‌کند.

## امکانات

- ورود حساب شخصی با شماره، کد یک‌بارمصرف و رمز دومرحله‌ای اختیاری
- چند حساب مستقل و Session مجزا
- ذخیره رمزگذاری‌شده Sessionها در Supabase؛ وابسته نبودن به فایل‌سیستم موقت Render
- بک‌آپ مخاطبین و حداکثر ۱۰۰ پیام آخر هر گفت‌وگوی خصوصی
- پنل مدیریت برای مشاهده حساب‌ها، مخاطبین، گفتگوها و پیام‌ها
- خروجی آرشیو HTML
- Mini App سازگار با `window.Soroush.WebApp` و ارسال `initData` به سرور
- اجرای مجدد بک‌آپ از پنل

## پیش‌نیازهای مهم

1. یک پروژه Supabase بساز.
2. فایل `supabase/schema.sql` را در SQL Editor اجرا کن.
3. در تنظیمات ربات سروش‌پلاس، آدرس Mini App را روی `https://YOUR-RENDER-URL/miniapp` تنظیم کن.
4. توکن همان ربات را در `SPLUS_BOT_TOKEN` قرار بده تا امضای `initData` بررسی شود.
5. در Render یک Web Service از همین پروژه بساز و متغیرهای محیطی را تنظیم کن.

## متغیرهای محیطی

- `SUPABASE_URL`: آدرس پروژه Supabase
- `SUPABASE_SERVICE_ROLE_KEY`: کلید service role؛ فقط در سرور
- `ADMIN_TOKEN`: رمز ورود پنل مدیریت
- `FERNET_KEY`: کلید رمزگذاری Sessionها
- `SPLUS_BOT_TOKEN`: توکن ربات سروش برای اعتبارسنجی Mini App
- `MINI_APP_URL`: آدرس مینی‌اپ
- `REQUIRE_MINIAPP_AUTH`: در محیط واقعی `true` بماند

ساخت کلید رمزگذاری:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## استقرار روی Render

- Runtime: Python
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health check: `/health`

می‌توان از `render.yaml` برای شروع تنظیمات استفاده کرد.

## ورود و بک‌آپ

1. مینی‌اپ را از داخل ربات باز کن.
2. شماره حساب شخصی سروش‌پلاس را وارد کن.
3. کد دریافت‌شده را وارد کن؛ در صورت فعال بودن تأیید دومرحله‌ای، رمز آن نیز خواسته می‌شود.
4. پس از ورود موفق، حساب ثبت و بک‌آپ در پس‌زمینه آغاز می‌شود.
5. با `ADMIN_TOKEN` وارد `/` شو.

## نکات فنی و محدودیت‌ها

- اتصال کاربری از کتابخانه متن‌باز [SPlusthon](https://github.com/shayanheidari01/SPlusthon) استفاده می‌کند. این کتابخانه تحت GPL-3.0 است و به‌صورت dependency نصب می‌شود؛ سورس آن در این ZIP کپی نشده است.
- `initData` طبق الگوریتم مستندات Mini App اعتبارسنجی می‌شود. در صورت تغییر الگوریتم امضای رسمی سروش‌پلاس، تابع `app/miniapp_auth.py` باید مطابق مستندات جدید اصلاح شود.
- ورود واقعی و بک‌آپ نیازمند دسترسی شبکه Render به سرورهای سروش‌پلاس است. این محیط ساخت، امکان اجرای تست زنده با شماره حساب واقعی را ندارد؛ پس از Deploy باید ابتدا با یک حساب آزمایشی بررسی شود.
- SPlusthon یک کلاینت ثالث است و ممکن است با تغییرات سمت سروش‌پلاس نیاز به بروزرسانی داشته باشد. استفاده باید مطابق شرایط سرویس باشد.
- برای حفظ حریم خصوصی، فقط حساب‌هایی را متصل کنید که مالک آن‌ها هستید یا اجازه صریح بک‌آپ آن‌ها را دارید.
- SMS auto-read در Mini App توسط SDK تضمین نشده؛ فیلد OTP از قابلیت autofill سیستم‌عامل پشتیبانی می‌کند، اگر مرورگر/سیستم‌عامل آن را ارائه دهد.
- فایل‌های session مانند کلید ورود حساب هستند. `FERNET_KEY` و `SUPABASE_SERVICE_ROLE_KEY` را هرگز در فرانت‌اند یا مخزن عمومی قرار ندهید.

## منبع کلاینت

- GitHub: https://github.com/shayanheidari01/SPlusthon
- PyPI: https://pypi.org/project/splusthon/
- API docs: https://shayanheidari01.github.io/SPlusthon/
