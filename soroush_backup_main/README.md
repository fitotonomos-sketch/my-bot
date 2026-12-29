# Soroush Plus Backup — Render + Supabase

نسخه اصلاح‌شده پروژه پشتیبان‌گیری چندحسابی حساب‌های شخصی سروش‌پلاس.

## قابلیت‌ها
- اتصال حساب شخصی با شماره، کد یک‌بارمصرف و رمز دومرحله‌ای اختیاری
- پشتیبانی از چند حساب با نشست مستقل و رمزگذاری‌شده
- ذخیره مخاطبین و حداکثر ۱۰۰ پیام آخر هر گفت‌وگوی خصوصی در Supabase
- پنل مدیریت با رمز مستقل `ADMIN_TOKEN`؛ هیچ شناسه عددی کاربر سروش‌پلاس برای مدیر لازم نیست
- مشاهده حساب‌ها، گفتگوها، پیام‌ها و مخاطبین؛ اجرای بک‌آپ مجدد؛ خروجی HTML
- Mini App برای دریافت شماره و کد؛ ورود خودکار SMS فقط در صورت پشتیبانی سیستم‌عامل/مرورگر
- صفحه وضعیت `/api/status` برای تشخیص دقیق تنظیمات Supabase و schema

## 1) Supabase
1. یک پروژه Supabase ایجاد کنید.
2. فایل `supabase/schema.sql` را کامل در SQL Editor همان پروژه اجرا کنید.
3. از Project Settings → API مقدار Project URL و کلید `service_role` (یا secret سمت سرور) را بردارید.
4. این دو مقدار را در Render با نام‌های دقیق زیر ثبت کنید: `SUPABASE_URL` و `SUPABASE_SERVICE_ROLE_KEY`.

**مهم:** کلید service role فقط در Environment Variables سرویس Render قرار بگیرد؛ هرگز در Mini App، مرورگر یا GitHub قرار ندهید.

## 2) Render
این ZIP اکنون ساختار مستقیم ریشه پروژه دارد؛ پس در Render:
- Root Directory: خالی یا `.`
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health Check: `/health`

متغیرهای محیطی لازم:
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `ADMIN_TOKEN` (رمز دلخواه قوی برای پنل)
- `FERNET_KEY` (با دستور زیر تولید شود)
- `SPLUS_BOT_TOKEN`
- `MINI_APP_URL` (بعد از ایجاد سرویس Render)
- `REQUIRE_MINIAPP_AUTH=true`

تولید کلید رمزگذاری:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## 3) Mini App و ربات
- URL مینی‌اپ در تنظیمات ربات: `https://YOUR-RENDER-URL/miniapp`
- همین آدرس را در `MINI_APP_URL` قرار دهید.
- `SPLUS_BOT_TOKEN` برای اعتبارسنجی داده امضاشده Mini App و اجرای ربات استفاده می‌شود.
- ورود به پنل وب در `/` با مقدار `ADMIN_TOKEN` است؛ این رمز هیچ ارتباطی با شناسه کاربری سروش‌پلاس ندارد.

## 4) عیب‌یابی
- `https://YOUR-RENDER-URL/api/status` وضعیت اتصال و متغیرهای مفقود را بدون نمایش مقادیر محرمانه نشان می‌دهد.
- `SUPABASE_URL` باید شبیه `https://<project-ref>.supabase.co` باشد.
- اگر `schema` یا جدول پیدا نشد، `supabase/schema.sql` را در همان پروژه اجرا کنید.
- اگر خطای 401/403 بود، کلید اشتباه است یا به‌جای service role از anon/public استفاده شده.
- اگر Mini App خطای امضا داد، مطمئن شوید از داخل ربات باز شده و `SPLUS_BOT_TOKEN` متعلق به همان ربات است.

## محدودیت‌های تست
کدهای پایتون بررسی نحوی شده‌اند؛ تست زنده نیازمند کلیدهای واقعی Supabase، توکن ربات و ورود آزمایشی سروش‌پلاس است. این ZIP به‌تنهایی نمی‌تواند اتصال واقعی حساب را در این محیط اثبات کند.

## وابستگی SPlusthon
از کتابخانه ثالث SPlusthon استفاده شده است (GPL-3.0): https://github.com/shayanheidari01/SPlusthon
سورس آن در ZIP کپی نشده و از PyPI نصب می‌شود. شرایط سرویس سروش‌پلاس را رعایت کنید و فقط حساب‌هایی را بک‌آپ بگیرید که مالک آن‌ها هستید یا مجوز صریح دارید.
