"""
وحدة التقديم الذكي على منصة كفيل (Kafiil Submitter).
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
# محددات CSS لنموذج التقديم في كفيل (مفصولة هنا لسهولة الصيانة)
# =============================================================================
CSS_SELECTORS: dict[str, list[str]] = {
    "login_indicators": [
        "a[href*='/login'].btn",
        "form[action*='login']",
        ":text('سجل دخولك لتتمكن من إضافة عرض')",
        "a:has-text('تسجيل الدخول')",
    ],
    "closed_indicators": [
        ":text('المشروع مغلق')",
        ":text('مغلق')",
        ":text('تم إغلاق المشروع')",
    ],
    "already_bid_indicators": [
        ":text('لقد قدمت عرضك')",
        ":text('تعديل عرضك')",
    ],
    "duration_input": [
        "form[action*='bid'] input[name='duration']",
        "form[action*='bid'] input[name='days']",
        "form[action*='offer'] input[name='duration']",
        "input[name='duration']",
        "input[name='delivery_duration']",
        "input[name='days']",
        "input[name='period']",
    ],
    "cost_input": [
        "form[action*='bid'] input[name='price']",
        "form[action*='bid'] input[name='cost']",
        "form[action*='offer'] input[name='price']",
        "input[name='price']",
        "input[name='cost']",
        "input[name='amount']",
    ],
    "details_textarea": [
        "form[action*='bid'] textarea[name='description']",
        "form[action*='bid'] textarea[name='details']",
        "form[action*='offer'] textarea[name='description']",
        "textarea[name='description']",
        "textarea[name='details']",
        "textarea[name='offer']",
        "textarea[name='comment']",
    ],
    "submit_button": [
        "form[action*='bid'] button[type='submit']",
        "form[action*='offer'] button[type='submit']",
        "button[type='submit']:has-text('أضف عرضك')",
        "button[type='submit']:has-text('إضافة عرض')",
        "button[type='submit']:has-text('تقديم العرض')",
    ],
    "error_alerts": [
        ".alert-danger",
        ".invalid-feedback",
        ".text-danger",
    ],
}


class KafiilSubmitter(BaseSubmitter):
    platform_key = "kafiil"
    platform_name_ar = "كفيل"

    def _is_login_required(self, page) -> bool:
        if "/login" in (page.url or "").lower():
            return True
        if first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=1500):
            return False
        for sel in CSS_SELECTORS["login_indicators"][:3]:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    return True
            except Exception:
                continue
        return False

    def _has_any(self, page, selectors: list[str]) -> bool:
        for sel in selectors:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    return True
            except Exception:
                continue
        return False

    def submit_bid(self, page, task: BidTask, control: BiddingSessionControl) -> SubmitResult:
        control.add_log(f"[كفيل] فتح المشروع: {task.project_title}")
        try:
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            return SubmitResult(task.project_url, self.platform_key, "failed", f"فشل تحميل الصفحة في كفيل: {exc}")

        if not human_sleep(2.0, 3.5, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف أثناء التحقق.")

        if self._is_login_required(page):
            resumed = control.request_manual_intervention(
                "مطلوب تسجيل الدخول إلى حسابك في منصة «كفيل» داخل المتصفح. "
                "سجّل الدخول يدوياً ثم اضغط «متابعة التقديم»."
            )
            if not resumed:
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف قبل تسجيل الدخول.")
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
            human_sleep(2.0, 3.5, control)
            if not self.ensure_no_captcha(page, control):
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if self._has_any(page, CSS_SELECTORS["already_bid_indicators"]):
            return SubmitResult(task.project_url, self.platform_key, "skipped_duplicate", "سبق التقديم على هذا المشروع في كفيل.")

        duration_loc = first_visible_locator(page, CSS_SELECTORS["duration_input"], timeout_ms=4000)
        cost_loc = first_visible_locator(page, CSS_SELECTORS["cost_input"], timeout_ms=4000)
        details_loc = first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=4000)
        submit_loc = first_visible_locator(page, CSS_SELECTORS["submit_button"], timeout_ms=4000)

        if not (duration_loc and cost_loc and details_loc):
            return SubmitResult(
                task.project_url,
                self.platform_key,
                "failed",
                "لم يتم العثور على حقول نموذج العرض في كفيل. تأكد من تسجيل الدخول أو راجع CSS_SELECTORS في kafiil_submitter.py.",
            )

        control.add_log(f"[كفيل] تعبئة العرض: المدة {int(task.duration_days)} أيام | السعر ${int(round(task.price))}")
        human_fill_input(duration_loc, str(int(task.duration_days)), control)
        if control.is_stopped():
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        human_fill_input(cost_loc, str(int(round(task.price))), control)
        if control.is_stopped():
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        human_fill_textarea(details_loc, task.proposal_text.strip(), control)
        if control.is_stopped():
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if submit_loc:
            try:
                submit_loc.scroll_into_view_if_needed()
            except Exception:
                pass

        if task.mode != "auto_submit":
            control.add_log(f"✅ [كفيل — تعبئة فقط] تمت التعبئة لمشروع «{task.project_title}». راجعه واضغط إرسال بنفسك.", level="success")
            return SubmitResult(task.project_url, self.platform_key, "filled", "تمت التعبئة للمراجعة اليدوية (Fill-Only).")

        if not submit_loc:
            return SubmitResult(task.project_url, self.platform_key, "failed", "لم يُعثر على زر الإرسال في كفيل.")

        control.add_log("[كفيل — إرسال تلقائي] جاري إرسال العرض...")
        submit_loc.click()
        time.sleep(3.5)

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        err_loc = first_visible_locator(page, CSS_SELECTORS["error_alerts"], timeout_ms=2000)
        if err_loc and (err_loc.inner_text() or "").strip():
            return SubmitResult(task.project_url, self.platform_key, "failed", f"رفض كفيل الإرسال: {err_loc.inner_text().strip()[:200]}")

        control.add_log(f"🚀 [كفيل — تم الإرسال] تم إرسال عرضك على «{task.project_title}» بنجاح.", level="success")
        return SubmitResult(task.project_url, self.platform_key, "submitted", "تم إرسال العرض تلقائياً بنجاح.")
