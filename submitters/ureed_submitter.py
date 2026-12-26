"""
وحدة التقديم الذكي على منصة أريد (Ureed Submitter).
جميع محددات CSS مفصولة في أعلى الملف لسهولة الصيانة والتحديث.
"""

from __future__ import annotations

import time

from submitters.base import (
    BaseSubmitter,
    BidTask,
    BiddingSessionControl,
    SubmitResult,
    first_visible_locator,
    human_fill_input,
    human_fill_textarea,
    human_sleep,
)

# =============================================================================
# محددات CSS لنموذج التقديم في أريد (مفصولة هنا لسهولة الصيانة)
# =============================================================================
CSS_SELECTORS: dict[str, list[str]] = {
    "login_indicators": [
        "a[href*='/login']",
        "form[action*='login']",
        "button:has-text('Sign in')",
        "button:has-text('تسجيل الدخول')",
    ],
    "open_bid_button": [
        "button:has-text('Submit a Proposal')",
        "button:has-text('Apply')",
        "button:has-text('تقديم عرض')",
        "a:has-text('تقديم عرض')",
    ],
    "duration_input": [
        "input[name='duration']",
        "input[name='delivery_time']",
        "input[name='days']",
        "input[name='estimated_duration']",
    ],
    "cost_input": [
        "input[name='bid']",
        "input[name='amount']",
        "input[name='price']",
        "input[name='cost']",
        "input[name='rate']",
    ],
    "details_textarea": [
        "textarea[name='cover_letter']",
        "textarea[name='proposal']",
        "textarea[name='description']",
        "textarea[name='details']",
        "textarea",
    ],
    "submit_button": [
        "button[type='submit']:has-text('Submit')",
        "button[type='submit']:has-text('تقديم')",
        "button[type='submit']:has-text('إرسال')",
        "form button[type='submit']",
    ],
    "error_alerts": [
        "[role='alert']",
        ".alert-danger",
        ".error-message",
        ".text-danger",
    ],
}


class UreedSubmitter(BaseSubmitter):
    platform_key = "ureed"
    platform_name_ar = "أريد"

    def _is_login_required(self, page) -> bool:
        if "/login" in (page.url or "").lower():
            return True
        if first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=1500):
            return False
        if first_visible_locator(page, CSS_SELECTORS["open_bid_button"], timeout_ms=1500):
            return False
        for sel in CSS_SELECTORS["login_indicators"][:2]:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    return True
            except Exception:
                continue
        return False

    def submit_bid(self, page, task: BidTask, control: BiddingSessionControl) -> SubmitResult:
        control.add_log(f"[أريد] فتح المشروع: {task.project_title}")
        try:
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            return SubmitResult(task.project_url, self.platform_key, "failed", f"فشل تحميل الصفحة في أريد: {exc}")

        if not human_sleep(3.0, 4.5, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف أثناء التحقق.")

        if self._is_login_required(page):
            resumed = control.request_manual_intervention(
                "مطلوب تسجيل الدخول إلى حسابك في منصة «أريد» داخل المتصفح. "
                "سجّل الدخول يدوياً ثم اضغط «متابعة التقديم»."
            )
            if not resumed:
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف قبل تسجيل الدخول.")
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
            human_sleep(3.0, 4.5, control)
            if not self.ensure_no_captcha(page, control):
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if not first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=1500):
            open_btn = first_visible_locator(page, CSS_SELECTORS["open_bid_button"], timeout_ms=3000)
            if open_btn:
                open_btn.click()
                human_sleep(2.0, 3.0, control)

        duration_loc = first_visible_locator(page, CSS_SELECTORS["duration_input"], timeout_ms=4000)
        cost_loc = first_visible_locator(page, CSS_SELECTORS["cost_input"], timeout_ms=4000)
        details_loc = first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=4000)
        submit_loc = first_visible_locator(page, CSS_SELECTORS["submit_button"], timeout_ms=4000)

        if not details_loc:
            return SubmitResult(
                task.project_url,
                self.platform_key,
                "failed",
                "لم يتم العثور على حقول تقديم العرض في أريد. تأكد من تسجيل الدخول أو راجع CSS_SELECTORS في ureed_submitter.py.",
            )

        control.add_log(f"[أريد] تعبئة العرض: المدة {int(task.duration_days)} أيام | السعر ${int(round(task.price))}")
        if duration_loc:
            human_fill_input(duration_loc, str(int(task.duration_days)), control)
        if cost_loc and not control.is_stopped():
            human_fill_input(cost_loc, str(int(round(task.price))), control)
        if not control.is_stopped():
            human_fill_textarea(details_loc, task.proposal_text.strip(), control)

        if control.is_stopped():
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if submit_loc:
            try:
                submit_loc.scroll_into_view_if_needed()
            except Exception:
                pass

        if task.mode != "auto_submit":
            control.add_log(f"✅ [أريد — تعبئة فقط] تمت التعبئة لمشروع «{task.project_title}». راجعه واضغط إرسال بنفسك.", level="success")
            return SubmitResult(task.project_url, self.platform_key, "filled", "تمت التعبئة للمراجعة اليدوية (Fill-Only).")

        if not submit_loc:
            return SubmitResult(task.project_url, self.platform_key, "failed", "لم يُعثر على زر الإرسال في أريد.")

        control.add_log("[أريد — إرسال تلقائي] جاري إرسال العرض...")
        submit_loc.click()
        time.sleep(3.5)

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        err_loc = first_visible_locator(page, CSS_SELECTORS["error_alerts"], timeout_ms=2000)
        if err_loc and (err_loc.inner_text() or "").strip():
            return SubmitResult(task.project_url, self.platform_key, "failed", f"تنبيه خطأ في أريد: {err_loc.inner_text().strip()[:200]}")

        control.add_log(f"🚀 [أريد — تم الإرسال] تم إرسال عرضك على «{task.project_title}» بنجاح.", level="success")
        return SubmitResult(task.project_url, self.platform_key, "submitted", "تم إرسال العرض تلقائياً بنجاح.")
