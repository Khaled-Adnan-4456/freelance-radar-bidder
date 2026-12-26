"""
إعدادات تطبيق "الراصد والمُقدِّم الذكي" (Freelance Radar & Smart Bidder).
يجمع الكلمات المفتاحية، مفاتيح API، إعدادات تيليجرام، وحدود الأمان للسلوك البشري.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv(*_args, **_kwargs):
        return False

# =============================================================================
# المسارات الأساسية للمشروع
# =============================================================================
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DB_PATH = BASE_DIR / "freelance_radar.db"
PROFILE_PATH = BASE_DIR / "profile.json"
RUNTIME_SETTINGS_PATH = BASE_DIR / "runtime_settings.json"
BROWSER_PROFILE_DIR = BASE_DIR / "browser_profile"

# =============================================================================
# المنصات المدعومة (المرحلة الأولى + خارطة المرحلة الثانية)
# =============================================================================
PLATFORMS: dict[str, dict[str, Any]] = {
    "mostaql": {
        "name_ar": "مستقل",
        "name_en": "Mostaql",
        "base_url": "https://mostaql.com",
        "projects_url": "https://mostaql.com/projects",
        "login_url": "https://mostaql.com/login",
        "phase": 1,
        "enabled": True,
        "uses_playwright_scrape": False,
        "min_proposal_chars": 200,
    },
    "nafezly": {
        "name_ar": "نفذلي",
        "name_en": "Nafezly",
        "base_url": "https://nafezly.com",
        "projects_url": "https://nafezly.com/projects",
        "login_url": "https://nafezly.com/login",
        "phase": 1,
        "enabled": True,
        "uses_playwright_scrape": False,
        "min_proposal_chars": 80,
    },
    "kafiil": {
        "name_ar": "كفيل",
        "name_en": "Kafiil",
        "base_url": "https://kafiil.com",
        "projects_url": "https://kafiil.com/projects",
        "login_url": "https://kafiil.com/login",
        "phase": 2,
        "enabled": True,
        "uses_playwright_scrape": False,
        "min_proposal_chars": 80,
    },
    "khamsat": {
        "name_ar": "خمسات (طلبات غير موجودة)",
        "name_en": "Khamsat Requests",
        "base_url": "https://khamsat.com",
        "projects_url": "https://khamsat.com/requests",
        "login_url": "https://khamsat.com/login",
        "phase": 2,
        "enabled": True,
        "uses_playwright_scrape": False,
        "min_proposal_chars": 60,
    },
    "bahr": {
        "name_ar": "بحر (Bahr.sa)",
        "name_en": "Bahr.sa",
        "base_url": "https://bahr.sa",
        "projects_url": "https://bahr.sa/projects",
        "login_url": "https://bahr.sa/login",
        "phase": 2,
        "enabled": True,
        "uses_playwright_scrape": True,
        "min_proposal_chars": 80,
    },
    "ureed": {
        "name_ar": "أريد (Ureed)",
        "name_en": "Ureed",
        "base_url": "https://app.ureed.com",
        "projects_url": "https://app.ureed.com/find-projects",
        "login_url": "https://app.ureed.com/login",
        "phase": 2,
        "enabled": True,
        "uses_playwright_scrape": True,
        "min_proposal_chars": 80,
    },
}

# =============================================================================
# الكلمات المفتاحية للفلترة السريعة حسب المجال
# =============================================================================
DOMAIN_KEYWORDS: dict[str, dict[str, list[str]]] = {
    "web_python": {
        "high": [
            "python", "بايثون", "flask", "فلاسك", "streamlit", "ستريمليت",
            "web scraping", "سحب بيانات", "استخراج بيانات", "سكربت", "سكريبت",
            "أتمتة", "اتمتة", "automation", "playwright", "selenium", "beautifulsoup",
            "صفحة هبوط", "landing page", "متجر الكتروني", "متجر إلكتروني",
            "طلب عبر واتساب", "واتساب", "سلة تسوق", "معالجة ملفات", "excel", "اكسل",
            "csv", "pdf", "بوت", "telegram", "تيليجرام", "api", "fastapi",
        ],
        "medium": [
            "موقع الكتروني", "موقع إلكتروني", "تطوير موقع", "برمجة موقع",
            "تطبيق ويب", "web app", "لوحة تحكم", "dashboard", "html", "css",
            "javascript", "تعديل موقع", "متجر", "برمجة", "مطور ويب", "مطور",
            "قاعدة بيانات", "sqlite", "مشاريع تخرج", "مشروع برمجي",
        ],
    },
    "ai_data": {
        "high": [
            "ذكاء اصطناعي", "ذكاء إصطناعي", "ai", "ai agent", "وكيل ذكاء",
            "وكلاء ذكاء", "llm", "gemini", "openai", "gpt", "chatgpt", "rag",
            "langchain", "opencv", "yolo", "رؤية حاسوب", "رؤية حاسوبية",
            "computer vision", "كشف كائنات", "scikit-learn", "tensorflow",
            "تعلم آلي", "تعلم الي", "machine learning", "deep learning",
            "تحليل بيانات", "data analysis", "pandas", "نموذج تنبؤ", "تصنيف صور",
            "معالجة لغة طبيعية", "nlp", "شات بوت", "chatbot",
        ],
        "medium": [
            "بيانات", "تنظيف بيانات", "تقرير بيانات", "رسم بياني", "إحصاء",
            "تنبؤ", "خوارزمية", "خوارزميات", "نموذج ذكاء", "أتمتة بالذكاء",
            "n8n", "make.com", "prompt", "برومبت",
        ],
    },
    "ui_tech_content": {
        "high": [
            "figma", "فيجما", "فيغما", "نموذج مبدئي", "نموذج أولي", "prototype",
            "wireframe", "ui/ux", "ui ux", "تصميم واجهة", "تصميم واجهات",
            "تقرير تقني", "تقارير تقنية", "تنسيق تقرير", "توثيق تقني",
            "توثيق برمجي", "دراسة تقنية", "مستند تقني",
        ],
        "medium": [
            "واجهة مستخدم", "تجربة مستخدم", "تصميم صفحة", "تصميم تطبيق",
            "تنسيق ملف", "عرض تقديمي تقني", "documentation", "readme",
        ],
    },
    "voiceover": {
        "high": [
            "تعليق صوتي", "معلق صوتي", "فويس أوفر", "فويس اوفر", "voiceover",
            "voice over", "سرد وثائقي", "كتب صوتية", "كتاب صوتي", "audiobook",
            "تسجيل صوتي", "تسجيل بيانات صوتية", "العربية الفصحى", "فصحى",
            "نبرة وثائقية", "دوبلاج", "إلقاء صوتي",
        ],
        "medium": [
            "صوت عربي", "فيديو موشن", "قراءة نص", "تسجيل مقاطع", "بودكاست",
            "audio dataset", "speech", "قارئ",
        ],
    },
}

# كلمات تدل على مشاريع ضخمة جداً أو غير مناسبة لمستوى مبتدئ-متوسط أو خارج المجال
EXCLUDE_KEYWORDS: list[str] = [
    "erp ضخم", "sap", "oracle erp", "نظام بنكي", "تطبيق توصيل مثل أوبر",
    "مثل اوبر", "مثل هنقرستيشن", "مثل طلبات", "فريق عمل متكامل",
    "شركة برمجة فقط", "شركات فقط", "دوام كامل", "عقد سنوي",
    "خبرة لا تقل عن 5 سنوات", "خبرة 5 سنوات", "خبرة 7 سنوات", "خبرة 10 سنوات",
    "senior", "architect", "devops kubernetes", "microservices enterprise",
    "مخططات معمارية", "تصميم فلل", "واجهات فلل", "فلل سكنية", "هوية عمرانية",
    "مهندس معماري", "تصميم معماري", "تصميم داخلي", "أوتوكاد", "autocad",
    "3d max", "ثري دي ماكس", "ريفيت", "revit", "محاسب قانوني", "محاماة",
    "محاسبة مالية", "تسويات مالية", "قيود محاسبية",
    "تسويق بالعمولة", "مبيعات ميدانية", "إعلانات ممولة سناب",
    "هوية بصرية", "تصميم شعار", "شعار وهوية", "مصمم جرافيك", "تصميم تغليف",
    "تغليف مبتكر", "packaging", "علب وأكياس", "بروشور", "موشن جرافيك",
    "مونتاج فيديو", "تحرير فيديو",
    "laravel", "لارافيل", "wordpress", "ووردبريس", "woocommerce", "ووكومرس",
    "shopify", "فلاتر", "flutter", "react native", "منصة عمل حر متكاملة",
    "متجر متعدد البائعين", "تطبيق توصيل",
]

# =============================================================================
# إعدادات الأمان ومحاكاة السلوك البشري (Playwright)
# =============================================================================
HTTP_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
}

REQUEST_TIMEOUT_SECONDS = 35
SCRAPE_PAGES_DEFAULT = 2
AUTO_REFRESH_MINUTES = 15

# الفواصل العشوائية (بالثواني) لتفادي الحظر ومحاكاة الاستخدام الطبيعي
FIELD_DELAY_MIN_SEC = 2.0
FIELD_DELAY_MAX_SEC = 5.0
PROJECT_DELAY_MIN_SEC = 30.0
PROJECT_DELAY_MAX_SEC = 90.0
TYPING_DELAY_MIN_MS = 35
TYPING_DELAY_MAX_MS = 95

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"


# =============================================================================
# إدارة الإعدادات الديناميكية (تُحفظ محلياً في runtime_settings.json أو .env)
# =============================================================================
def load_runtime_settings() -> dict[str, Any]:
    """قراءة الإعدادات المحفوظة من الواجهة مع دمجها مع متغيرات البيئة."""
    saved: dict[str, Any] = {}
    if RUNTIME_SETTINGS_PATH.exists():
        try:
            saved = json.loads(RUNTIME_SETTINGS_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            saved = {}

    return {
        "gemini_api_key": saved.get("gemini_api_key") or os.getenv("GEMINI_API_KEY", ""),
        "gemini_model": saved.get("gemini_model") or os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
        "telegram_bot_token": saved.get("telegram_bot_token") or os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "telegram_chat_id": saved.get("telegram_chat_id") or os.getenv("TELEGRAM_CHAT_ID", ""),
        "telegram_enabled": bool(
            saved.get(
                "telegram_enabled",
                os.getenv("TELEGRAM_ENABLED", "false").lower() in {"1", "true", "yes"},
            )
        ),
        "telegram_min_score": int(saved.get("telegram_min_score", 80)),
        "scrape_pages": int(saved.get("scrape_pages", SCRAPE_PAGES_DEFAULT)),
        "auto_refresh_minutes": int(saved.get("auto_refresh_minutes", AUTO_REFRESH_MINUTES)),
        "project_delay_min": int(saved.get("project_delay_min", int(PROJECT_DELAY_MIN_SEC))),
        "project_delay_max": int(saved.get("project_delay_max", int(PROJECT_DELAY_MAX_SEC))),
    }


def save_runtime_settings(settings: dict[str, Any]) -> None:
    """حفظ الإعدادات من واجهة Streamlit بشكل آمن في runtime_settings.json."""
    RUNTIME_SETTINGS_PATH.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_profile() -> dict[str, Any]:
    """تحميل ملف profile.json الشخصي."""
    if not PROFILE_PATH.exists():
        raise FileNotFoundError(f"لم يتم العثور على ملف الملف الشخصي: {PROFILE_PATH}")
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def save_profile(profile: dict[str, Any]) -> None:
    """حفظ التعديلات على ملف profile.json."""
    PROFILE_PATH.write_text(
        json.dumps(profile, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def get_enabled_domains(profile: dict[str, Any] | None = None) -> list[str]:
    """إرجاع قائمة المجالات المفعّلة في الملف الشخصي (بما فيها تفعيل/إيقاف التعليق الصوتي)."""
    data = profile if profile is not None else load_profile()
    domains = data.get("domains", {})
    return [key for key, meta in domains.items() if meta.get("enabled", False)]
