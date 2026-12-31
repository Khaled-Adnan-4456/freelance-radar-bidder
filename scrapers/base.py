"""
الفئة الأساسية وأدوات التحليل المشتركة لجميع راصدات المنصات (Scrapers).
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

from config import BROWSER_PROFILE_DIR, HTTP_HEADERS, REQUEST_TIMEOUT_SECONDS

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

_CHALLENGE_MARKERS = (
    "cf-browser-verification",
    "cf-turnstile",
    "challenges.cloudflare.com",
    "just a moment...",
    "checking your browser",
    "g-recaptcha",
    "h-captcha",
)


@dataclass
class ScrapedProject:
    platform: str
    title: str
    project_url: str
    brief: str = ""
    full_description: str = ""
    budget_text: str = ""
    budget_min: float | None = None
    budget_max: float | None = None
    duration_text: str = ""
    bids_count: int = 0
    published_at_text: str = ""
    published_at_utc: str = ""
    client_name: str = ""
    skills: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def to_western_digits(text: str) -> str:
    return (text or "").translate(_ARABIC_DIGITS)


def parse_arabic_bids_count(text: str) -> int:
    """تحويل نص عدد العروض العربي إلى رقم صحيح (مثال: 'عرض واحد' -> 1، 'أضف أول عرض' -> 0)."""
    cleaned = to_western_digits(text or "").strip()
    if not cleaned:
        return 0
    if any(
        k in cleaned
        for k in ("أضف أول عرض", "اضف اول عرض", "لا توجد عروض", "لا عروض", "بدون عروض")
    ):
        return 0
    nums = re.findall(r"\d+", cleaned)
    if nums:
        return int(nums[0])
    if "عرض واحد" in cleaned or cleaned == "عرض":
        return 1
    if "عرضان" in cleaned or "عرضين" in cleaned:
        return 2
    return 0


def parse_budget_range(budget_text: str) -> tuple[float | None, float | None]:
    """استخراج الحد الأدنى والأعلى للميزانية بالدولار من نص الميزانية."""
    cleaned = to_western_digits(budget_text or "").replace(",", "")
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", cleaned)]
    if not nums:
        return None, None
    if len(nums) == 1:
        return nums[0], nums[0]
    return min(nums[0], nums[1]), max(nums[0], nums[1])


def parse_datetime_or_relative(raw_text: str, iso_attr: str = "") -> str:
    """
    تحويل datetime الصريح أو الوقت النسبي العربي ('منذ 7 دقائق') إلى صيغة UTC ISO.
    """
    if iso_attr:
        cleaned_iso = iso_attr.strip().replace("Z", "+00:00")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(cleaned_iso[:19], fmt).replace(tzinfo=timezone.utc)
                return dt.isoformat()
            except ValueError:
                continue
        try:
            dt = datetime.fromisoformat(cleaned_iso)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat()
        except ValueError:
            pass

    now = datetime.now(timezone.utc).replace(microsecond=0)
    txt = to_western_digits(raw_text or "").strip()
    if not txt:
        return now.isoformat()

    if any(k in txt for k in ("الآن", "الان", "ثانية", "ثوان", "لحظة")):
        return now.isoformat()

    nums = re.findall(r"\d+", txt)
    val = int(nums[0]) if nums else None

    if "دقيقة" in txt or "دقائق" in txt or "دقيقتين" in txt:
        mins = val if val is not None else (2 if "دقيقتين" in txt else 1)
        return (now - timedelta(minutes=mins)).isoformat()
    if "ساعة" in txt or "ساعات" in txt or "ساعتين" in txt:
        hrs = val if val is not None else (2 if "ساعتين" in txt else 1)
        return (now - timedelta(hours=hrs)).isoformat()
    if "يوم" in txt or "أيام" in txt or "ايام" in txt or "يومين" in txt:
        days = val if val is not None else (2 if "يومين" in txt else 1)
        return (now - timedelta(days=days)).isoformat()
    if "أسبوع" in txt or "اسبوع" in txt or "أسابيع" in txt or "اسابيع" in txt:
        weeks = val if val is not None else (2 if ("أسبوعين" in txt or "اسبوعين" in txt) else 1)
        return (now - timedelta(weeks=weeks)).isoformat()
    if "شهر" in txt or "أشهر" in txt or "اشهر" in txt:
        months = val if val is not None else (2 if "شهرين" in txt else 1)
        return (now - timedelta(days=months * 30)).isoformat()

    return now.isoformat()


def detect_bot_challenge(html_text: str, status_code: int = 200) -> bool:
    """
    الكشف فقط عمّا إذا كانت الصفحة تطلب تحققاً بشرياً (CAPTCHA / Cloudflare)
    دون أي محاولة لتجاوزه، لإبلاغ المستخدم بوضوح.
    """
    if status_code in (403, 429, 503):
        lower = (html_text or "").lower()
        if any(m in lower for m in _CHALLENGE_MARKERS) or len(lower) < 12000:
            return True
    lower = (html_text or "").lower()
    if "just a moment..." in lower and "cloudflare" in lower:
        return True
    return False


def make_soup(html_text: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html_text, "lxml")
    except Exception:
        return BeautifulSoup(html_text, "html.parser")


class BaseScraper(ABC):
    """واجهة موحدة لراصدات منصات العمل الحر."""

    platform_key: str = ""
    platform_name_ar: str = ""

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update(HTTP_HEADERS)

    def fetch_html(self, url: str) -> str:
        resp = self.session.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
        if detect_bot_challenge(resp.text, resp.status_code):
            raise RuntimeError(
                f"الموقع ({self.platform_name_ar}) طلب تحققاً بشرياً أو قيّد الطلبات المؤقتة (HTTP {resp.status_code}). "
                f"يرجى فتح المنصة في المتصفح يدوياً أو إعادة المحاولة لاحقاً."
            )
        resp.raise_for_status()
        return resp.text

    def fetch_html_with_playwright(
        self,
        url: str,
        *,
        wait_selector: str | None = None,
        wait_ms: int = 3500,
    ) -> str:
        """
        جلب HTML للصفحات التي تعتمد على JavaScript (SPA) عبر Playwright
        باستخدام الجلسة المحفوظة (browser_profile/) دون أي محاولة لتجاوز CAPTCHA.
        """
        import asyncio
        import sys

        if sys.platform.startswith("win"):
            try:
                asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
            except Exception:
                pass

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            # استخدام محرك Chrome/Edge المدمج تلقائياً عند عدم تثبيت playwright
            from submitters.cdp_compat import CDPBrowserContext

            ctx = CDPBrowserContext(user_data_dir=BROWSER_PROFILE_DIR, locale="ar-SA")
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=40000)
                if wait_selector:
                    try:
                        page.wait_for_selector(wait_selector, timeout=10000)
                    except Exception:
                        pass
                page.wait_for_timeout(wait_ms)
                html_text = page.content()
                if detect_bot_challenge(html_text, 200):
                    raise RuntimeError(
                        f"الموقع ({self.platform_name_ar}) عرض صفحة تحقق بشري (CAPTCHA/Cloudflare). "
                        f"افتح الموقع يدوياً من زر «تسجيل الدخول اليدوي» لحل التحقق وحفظ الجلسة."
                    )
                return html_text
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass

        BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        launch_kwargs = {
            "user_data_dir": str(BROWSER_PROFILE_DIR),
            "headless": False,
            "locale": "ar-SA",
            "viewport": {"width": 1280, "height": 800},
        }

        with sync_playwright() as p:
            context = None
            last_err: Exception | None = None
            for channel in (None, "chrome", "msedge"):
                try:
                    if channel is None:
                        context = p.chromium.launch_persistent_context(**launch_kwargs)
                    else:
                        context = p.chromium.launch_persistent_context(channel=channel, **launch_kwargs)
                    break
                except Exception as err:
                    last_err = err
            if context is None:
                raise RuntimeError(f"تعذر تشغيل المتصفح لـ Playwright: {last_err}")

            try:
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=40000)
                if wait_selector:
                    try:
                        page.wait_for_selector(wait_selector, timeout=10000)
                    except Exception:
                        pass
                page.wait_for_timeout(wait_ms)
                html_text = page.content()
                if detect_bot_challenge(html_text, 200):
                    raise RuntimeError(
                        f"الموقع ({self.platform_name_ar}) عرض صفحة تحقق بشري (CAPTCHA/Cloudflare). "
                        f"افتح الموقع يدوياً من زر «تسجيل الدخول اليدوي» لحل التحقق وحفظ الجلسة."
                    )
                return html_text
            finally:
                try:
                    context.close()
                except Exception:
                    pass

    @abstractmethod
    def scrape_projects(self, max_pages: int = 2) -> list[ScrapedProject]:
        """جلب أحدث المشاريع المنشورة على المنصة."""

    @abstractmethod
    def fetch_project_details(self, project_url: str) -> dict[str, Any]:
        """جلب التفاصيل الكاملة لمشروع واحد (الوصف، الميزانية، المدة، المهارات)."""
