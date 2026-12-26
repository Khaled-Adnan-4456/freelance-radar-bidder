# 🎯 الراصد والمُقدِّم الذكي (Freelance Radar & Smart Bidder)

تطبيق Python متكامل بواجهة **Streamlit عربية بالكامل (RTL)** يجمع بين:
1. **رصد وتقييم فرص العمل الحر تلقائياً** من المنصات العربية وحفظها في SQLite بدون تكرار مع تقييم ذكي عبر **Gemini API** (ووضع احتياطي بالكلمات المفتاحية).
2. **توليد عروض مخصصة والتقديم الآمن عبر Playwright** فقط على المشاريع التي تحددها بنفسك، بوضعي **التعبئة للمراجعة (Fill-Only، الافتراضي)** و**الإرسال التلقائي (Auto-Submit)**.

---

## 📁 هيكلة المشروع (المرحلتان الأولى والثانية — جميع المنصات الـ 6)

```text
freelance-radar-bidder/
├── app.py                      # واجهة Streamlit العربية المتكاملة (4 تبويبات + RTL)
├── profile.json                # ملفك الشخصي، مستواك، مجالاتك، وروابط نماذج أعمالك
├── config.py                   # الكلمات المفتاحية، مفاتيح API، وإعدادات تيليجرام والأمان
├── database.py                 # إدارة SQLite (projects, submissions, proposal_drafts)
├── ai_engine.py                # الفلترة، التقييم عبر Gemini، وتوليد العروض والسعر والمدة
├── notifier.py                 # تنبيهات بوت تيليجرام للفرص >= 80%
├── scrapers/
│   ├── __init__.py
│   ├── base.py                 # الفئة الأساسية + تحليل التواريخ والميزانيات + دعم Playwright للـ SPA
│   ├── mostaql_scraper.py      # راصد منصة مستقل (CSS Selectors مفصولة بالأعلى)
│   ├── nafezly_scraper.py      # راصد منصة نفذلي (CSS Selectors مفصولة بالأعلى)
│   ├── kafiil_scraper.py       # راصد منصة كفيل (CSS Selectors مفصولة بالأعلى)
│   ├── khamsat_scraper.py      # راصد خمسات — طلبات الخدمات غير الموجودة
│   ├── bahr_scraper.py         # راصد منصة بحر السعودية (Next.js عبر Playwright)
│   ├── ureed_scraper.py        # راصد منصة أريد (SPA عبر Playwright)
│   └── manager.py              # المنسّق المستقل (try/except لكل منصة)
├── submitters/
│   ├── __init__.py
│   ├── base.py                 # السلوك البشري + الإيقاف عند CAPTCHA/Login
│   ├── mostaql_submitter.py    # مُقدِّم منصة مستقل
│   ├── nafezly_submitter.py    # مُقدِّم منصة نفذلي
│   ├── kafiil_submitter.py     # مُقدِّم منصة كفيل
│   ├── khamsat_submitter.py    # مُقدِّم خمسات (طلبات الخدمات غير الموجودة)
│   ├── bahr_submitter.py       # مُقدِّم منصة بحر السعودية
│   ├── ureed_submitter.py      # مُقدِّم منصة أريد
│   └── runner.py               # جلسة Playwright الدائمة (browser_profile/) ومنع التكرار
├── tests/
│   └── test_core.py            # اختبارات التحقق الشاملة للمنصات الـ 6 والنظام الأساسي
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## 💻 خطوات التشغيل الكاملة على Windows داخل VS Code

### 1. فتح مجلد المشروع في VS Code
1. افتح **VS Code** واختر `File -> Open Folder...` ثم اختر مجلد `freelance-radar-bidder`.
2. افتح الطرفية المدمجة بالضغط على ``Ctrl + ` `` (تأكد أنها **PowerShell**).

### 2. التشغيل المباشر باستخدام Python 3.13 (المثبّت عليه Streamlit وPandas مسبقاً)
يمكنك التشغيل مباشرةً دون إعادة تحميل `streamlit` أو `pandas` عبر:
```powershell
py -3.13 -m pip install google-genai playwright
py -3.13 -m streamlit run app.py
```
أو عبر النقر المزدوج على ملف `run_app.bat` داخل مجلد المشروع.

*(وفي حال رغبت لاحقاً ببيئة افتراضية معزولة ترث الحزم المثبّتة بدون إعادة تحميلها:)*
```powershell
py -3.13 -m venv .venv --system-site-packages
.\.venv\Scripts\Activate.ps1
```

### 3. تثبيت الحزم الناقصة فقط (بدون إعادة تحميل Streamlit/Pandas)
```powershell
py -3.13 -m pip install google-genai playwright
```
> **💡 توفير 150+ MB من التحميل على Windows:** لديك **Google Chrome** و**Microsoft Edge** مثبّتان مسبقاً، لذلك يمكنك تخطّي `playwright install chromium` بالكامل؛ حيث يكتشف التطبيق متصفح Chrome/Edge المثبّت تلقائياً ويستخدمه مع جلسة `browser_profile/` الدائمة!

### 4. إعداد مفاتيح API (اختياري قبل التشغيل)
يمكنك نسخ `.env.example` إلى `.env` وتعبئة `GEMINI_API_KEY` وبيانات تيليجرام، **أو إدخالها مباشرة من تبويب «الإعدادات والملف الشخصي»** داخل الواجهة بعد التشغيل:
```powershell
Copy-Item .env.example .env
```
> حتى بدون مفتاح Gemini API، يعمل التطبيق مباشرة بالوضع الاحتياطي بالكلمات المفتاحية!

### 5. تشغيل التطبيق (مع دعم PWA كامل واختصار سطح المكتب)
```powershell
py -3.13 server.py
```
أو عبر النقر المزدوج على **`run_app.bat`**.
سيفتح التطبيق على `http://localhost:8501` مع تفعيل:
- `/manifest.json` و `/sw.js` (Service Worker جذري) و `/favicon.ico` وأيقونات `192x192` و `512x512`.
- وسوم SEO و Open Graph العربية داخل `<head>`.
- زر **«📲 إضافة اختصار لسطح المكتب / تثبيت التطبيق»** (يعمل بضغطة زر على Chrome/Edge/Android مع دليل آيفون Safari وإخفاء تلقائي بعد التثبيت).
- صفحة خطأ `404` عربية مخصصة وصفحة عدم اتصال `/offline.html`.

*(كما يمكنك التشغيل الكلاسيكي عبر `py -3.13 -m streamlit run app.py` عند الحاجة).*

---

## 🛡️ خطوات أول استخدام آمن

1. افتح تبويب **«الإعدادات والملف الشخصي»** وحدّث روابط أعمالك الحقيقية في `portfolio_links` (ويمكنك تفعيل/إيقاف مسار **التعليق الصوتي** بضغطة زر).
2. انتقل إلى **«سلة التقديم»** واضغط **«🔐 فتح المتصفح لتسجيل الدخول اليدوي»**:
   - سيُفتح متصفح Chromium بملف جلسة دائم داخل مجلد `browser_profile/`.
   - سجّل دخولك يدوياً مرة واحدة في **مستقل** و**نفذلي**، ثم اضغط **«إنهاء وإغلاق المتصفح»** لحفظ الجلسة دون تخزين أي كلمة مرور في الكود.
3. من الشريط الجانبي اضغط **«🔄 تحديث الفرص الآن»** لرصد أحدث المشاريع وتقييمها.
4. حدد من تبويب **«راصد الفرص»** المشاريع المناسبة فقط عبر مربعات الاختيار.
5. انتقل إلى **«سلة التقديم»**، اضغط **«✨ توليد عروض للمشاريع المحددة»**، راجع السعر والمدة والنص، ثم ابدأ التقديم بالوضع الافتراضي الآمن (**Fill-Only**).
