"""
الوحدة الأساسية للتقديم الذكي الآمن عبر Playwright.
توفر:
- إدارة حالة الجلسة والإيقاف المؤقت عند CAPTCHA أو تسجيل الدخول (دون أي محاولة لتجاوز التحقق).
- محاكاة الكتابة البشرية والفواصل العشوائية (2-5 ثوانٍ بين الحقول، 30-90 ثانية بين المشاريع).
- دعم وضعين: التعبئة للمراجعة (fill_only) والإرسال التلقائي (auto_submit).
"""

from __future__ import annotations

import random
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from config import (
    FIELD_DELAY_MAX_SEC,
    FIELD_DELAY_MIN_SEC,
    TYPING_DELAY_MAX_MS,
    TYPING_DELAY_MIN_MS,
)

# محددات عامة لاكتشاف ظهور CAPTCHA أو صفحة تحقق (للتوقف والتنبيه فقط)
CAPTCHA_SELECTORS: list[str] = [
    "iframe[src*='recaptcha']",
    "iframe[src*='hcaptcha']",
    "iframe[src*='challenges.cloudflare.com']",
    ".g-recaptcha",
    ".h-captcha",
    ".cf-turnstile",
    "#cf-challenge-running",
    "input[name='cf-turnstile-response']",
]

CAPTCHA_TEXT_HINTS: tuple[str, ...] = (
    "just a moment",
    "verify you are human",
    "checking your browser",
    "تحقق أنك إنسان",
    "تأكد أنك لست روبوت",
)


@dataclass
class BidTask:
    """مهمة تقديم واحدة لمشروع حدده المستخدم."""

    project_url: str
    project_title: str
    platform: str
    proposal_text: str
    price: float
    duration_days: int
    portfolio_link: str = ""
    mode: str = "fill_only"  # fill_only | auto_submit


@dataclass
class SubmitResult:
    """نتيجة محاولة التقديم على مشروع واحد."""

    project_url: str
    platform: str
    status: str  # filled | submitted | failed | skipped_duplicate | cancelled
    message: str = ""


class BiddingSessionControl:
    """
    وحدة تحكم آمنة بين واجهة Streamlit وخيط Playwright الخلفي:
    - تبث السجل المباشر (Live Log).
    - تدير الإيقاف المؤقت عند CAPTCHA / Login واستئناف العمل بعد الحل اليدوي.
    - تدير إبقاء المتصفح مفتوحاً في وضع Fill-Only حتى ينتهي المستخدم من الضغط على إرسال.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._resume_event = threading.Event()
        self._resume_event.set()
        self._stop_event = threading.Event()
        self._close_browser_event = threading.Event()

        self.running: bool = False
        self.paused_for_manual: bool = False
        self.pause_reason: str = ""
        self.waiting_for_review_close: bool = False
        self.current_index: int = 0
        self.total_tasks: int = 0
        self.current_project_title: str = ""
        self.logs: list[dict[str, str]] = []
        self.results: list[SubmitResult] = []

    def reset(self, total_tasks: int) -> None:
        with self._lock:
            self._stop_event.clear()
            self._resume_event.set()
            self._close_browser_event.clear()
            self.running = True
            self.paused_for_manual = False
            self.pause_reason = ""
            self.waiting_for_review_close = False
            self.current_index = 0
            self.total_tasks = total_tasks
            self.current_project_title = ""
            self.logs = []
            self.results = []

    def add_log(self, message: str, level: str = "info") -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        with self._lock:
            self.logs.append({"time": ts, "level": level, "message": message})

    def add_result(self, result: SubmitResult) -> None:
        with self._lock:
            self.results.append(result)

    def set_progress(self, index: int, title: str) -> None:
        with self._lock:
            self.current_index = index
            self.current_project_title = title

    def is_stopped(self) -> bool:
        return self._stop_event.is_set()

    def request_stop(self) -> None:
        self._stop_event.set()
        self._resume_event.set()
        self._close_browser_event.set()
        self.add_log("تم طلب إيقاف جلسة التقديم من قِبل المستخدم.", level="warning")

    def request_manual_intervention(self, reason: str) -> bool:
        """
        يوقف التنفيذ مؤقتاً ويُظهر تنبيهاً للمستخدم للحل اليدوي (تسجيل دخول أو CAPTCHA).
        يُرجع True عند الاستئناف، وFalse إذا اختار المستخدم الإيقاف.
        """
        with self._lock:
            self.paused_for_manual = True
            self.pause_reason = reason
            self._resume_event.clear()
        self.add_log(f"⏸️ توقف مؤقت مطلوب: {reason}", level="warning")

        while not self._resume_event.is_set():
            if self._stop_event.is_set():
                with self._lock:
                    self.paused_for_manual = False
                return False
            time.sleep(0.3)

        with self._lock:
            self.paused_for_manual = False
            self.pause_reason = ""
        if self._stop_event.is_set():
            return False
        self.add_log("▶️ تم استئناف التقديم بعد الحل اليدوي.", level="success")
        return True

    def resume_after_manual(self) -> None:
        self._resume_event.set()

    def wait_until_browser_closed_by_user(self, message: str) -> None:
        """في وضع Fill-Only: نُبقي المتصفح مفتوحاً ليراجع المستخدم التبويبات ويضغط إرسال بنفسه."""
        with self._lock:
            self.waiting_for_review_close = True
            self._close_browser_event.clear()
        self.add_log(message, level="success")
        while not self._close_browser_event.is_set() and not self._stop_event.is_set():
            time.sleep(0.4)
        with self._lock:
            self.waiting_for_review_close = False

    def request_close_browser(self) -> None:
        self._close_browser_event.set()

    def finish(self) -> None:
        with self._lock:
            self.running = False
            self.paused_for_manual = False
            self.waiting_for_review_close = False

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running,
                "paused_for_manual": self.paused_for_manual,
                "pause_reason": self.pause_reason,
                "waiting_for_review_close": self.waiting_for_review_close,
                "current_index": self.current_index,
                "total_tasks": self.total_tasks,
                "current_project_title": self.current_project_title,
                "logs": list(self.logs),
                "results": list(self.results),
            }


def human_sleep(
    min_sec: float = FIELD_DELAY_MIN_SEC,
    max_sec: float = FIELD_DELAY_MAX_SEC,
    control: BiddingSessionControl | None = None,
) -> bool:
    """انتظار عشوائي قابل للمقاطعة عند الضغط على إيقاف."""
    duration = random.uniform(min_sec, max_sec)
    deadline = time.time() + duration
    while time.time() < deadline:
        if control and control.is_stopped():
            return False
        time.sleep(min(0.35, max(0.05, deadline - time.time())))
    return True


def human_fill_input(locator, value: str, control: BiddingSessionControl | None = None) -> None:
    """كتابة رقم أو نص قصير داخل حقل إدخال بمحاكاة بشرية."""
    locator.scroll_into_view_if_needed()
    locator.click()
    time.sleep(random.uniform(0.25, 0.6))
    # مسح القيمة السابقة إن وجدت
    try:
        locator.fill("")
    except Exception:
        locator.press("Control+A")
        locator.press("Backspace")
    delay = random.randint(TYPING_DELAY_MIN_MS, TYPING_DELAY_MAX_MS)
    locator.press_sequentially(str(value), delay=delay)
    human_sleep(FIELD_DELAY_MIN_SEC, FIELD_DELAY_MAX_SEC, control)


def human_fill_textarea(locator, text: str, control: BiddingSessionControl | None = None) -> None:
    """
    كتابة نص العرض داخل مربع النص بمحاكاة طبيعية وسلسة
    (كتابة تدريجية بتأخيرات بشرية مع مراعاة عدم إطالة النص الطويل بشكل مفرط).
    """
    locator.scroll_into_view_if_needed()
    locator.click()
    time.sleep(random.uniform(0.3, 0.7))
    try:
        locator.fill("")
    except Exception:
        locator.press("Control+A")
        locator.press("Backspace")

    # تقسيم النص إلى فقرات/جمل قصيرة مع توقف طبيعي بسيط بين الفقرات
    paragraphs = text.split("\n")
    for p_idx, para in enumerate(paragraphs):
        if control and control.is_stopped():
            return
        if para:
            # سرعة كتابة طبيعية مريحة (20-45ms للحرف في النصوص الطويلة)
            delay = random.randint(20, 45)
            locator.press_sequentially(para, delay=delay)
        if p_idx < len(paragraphs) - 1:
            locator.press("Enter")
            time.sleep(random.uniform(0.25, 0.65))

    human_sleep(FIELD_DELAY_MIN_SEC, FIELD_DELAY_MAX_SEC, control)


def first_visible_locator(page, selectors: list[str], timeout_ms: int = 3000):
    """إرجاع أول محدد CSS ظاهر في الصفحة من قائمة المحددات الاحتياطية."""
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0:
                loc.wait_for(state="visible", timeout=timeout_ms)
                return loc
        except Exception:
            continue
    return None


def detect_captcha_on_page(page) -> bool:
    """اكتشاف وجود CAPTCHA أو تحقق Cloudflare في الصفحة الحالية."""
    for sel in CAPTCHA_SELECTORS:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible():
                return True
        except Exception:
            continue
    try:
        title = (page.title() or "").lower()
        body_snippet = (page.locator("body").inner_text(timeout=2000) or "")[:1500].lower()
        combined = f"{title} {body_snippet}"
        if any(hint in combined for hint in CAPTCHA_TEXT_HINTS):
            return True
    except Exception:
        pass
    return False


class BaseSubmitter(ABC):
    """الواجهة الموحدة لجميع وحدات التقديم بالمنصات."""

    platform_key: str = ""
    platform_name_ar: str = ""

    def ensure_no_captcha(self, page, control: BiddingSessionControl) -> bool:
        """إذا ظهر CAPTCHA نوقف التنفيذ مؤقتاً وننتظر حله يدوياً من المستخدم."""
        while detect_captcha_on_page(page):
            resumed = control.request_manual_intervention(
                f"ظهر تحقق بشري (CAPTCHA / Cloudflare) في منصة {self.platform_name_ar}. "
                f"يرجى حله يدوياً داخل نافذة المتصفح ثم الضغط على زر «متابعة التقديم»."
            )
            if not resumed:
                return False
            time.sleep(1.0)
        return True

    @abstractmethod
    def submit_bid(self, page, task: BidTask, control: BiddingSessionControl) -> SubmitResult:
        """فتح صفحة المشروع وتعبئة العرض (أو إرساله في وضع auto_submit)."""
