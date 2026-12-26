"""
وحدة التقديم الذكي على خمسات — قسم طلبات الخدمات غير الموجودة (Khamsat Submitter).
جميع محددات CSS مفصولة في أعلى الملف لسهولة الصيانة والتحديث.
ملاحظة: في طلبات خمسات، التقديم يكون غالباً بإضافة عرض نصي/تعليق، ومع ذلك يدعم الكود
تعبئة السعر والمدة أيضاً إذا كانت ظاهرة في نموذج الطلب.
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
# محددات CSS لقسم طلبات الخدمات غير الموجودة في خمسات (مفصولة بالأعلى)
# =============================================================================
CSS_SELECTORS: dict[str, list[str]] = {
    "login_indicators": [
        "a[href*='accounts.hsoub.com/login']",
        "a[href*='/login'].button",
        "form[action*='login']",
        ":text('سجل دخولك')",
    ],
    "closed_indicators": [
        ":text('الطلب مغلق')",
        ":text('تم إغلاق هذا الطلب')",
    ],
    # حقول اختيارية في حال وجود تسعير أو مدة
    "duration_input": [
        "input[name='delivery_duration']",
        "input[name='duration']",
        "input[name='period']",
    ],
    "cost_input": [
        "input[name='price']",
        "input[name='cost']",
        "input[name='budget']",
    ],
    # مربع نص العرض / الرد على الطلب في خمسات
    "details_textarea": [
        "form[action*='proposal'] textarea",
        "form[action*='comment'] textarea",
        "form[action*='requests'] textarea",
        "textarea[name='content']",
        "textarea[name='details']",
        "textarea[name='comment']",
        "textarea#proposal_content",
        "textarea",
    ],
    "submit_button": [
        "form[action*='proposal'] button[type='submit']",
        "form[action*='comment'] button[type='submit']",
        "button[type='submit']:has-text('أضف عرضك')",
        "button[type='submit']:has-text('أضف رد')",
        "button[type='submit']:has-text('أضف تعليق')",
        "button[type='submit']:has-text('إرسال')",
    ],
    "error_alerts": [
        ".alert-danger",
        ".notification.is-danger",
        ".help.is-danger",
    ],
}


class KhamsatSubmitter(BaseSubmitter):
    platform_key = "khamsat"
    platform_name_ar = "خمسات (طلبات غير موجودة)"

    def _is_login_required(self, page) -> bool:
        url_lower = (page.url or "").lower()
        if "/login" in url_lower or "accounts.hsoub.com" in url_lower:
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

    def submit_bid(self, page, task: BidTask, control: BiddingSessionControl) -> SubmitResult:
        control.add_log(f"[خمسات] فتح طلب الخدمة: {task.project_title}")
        try:
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            return SubmitResult(task.project_url, self.platform_key, "failed", f"فشل تحميل صفحة الطلب في خمسات: {exc}")

        if not human_sleep(2.0, 3.5, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف أثناء التحقق.")

        if self._is_login_required(page):
            resumed = control.request_manual_intervention(
                "مطلوب تسجيل الدخول إلى حسابك في «خمسات» (حساب حسوب) داخل المتصفح. "
                "سجّل الدخول يدوياً ثم اضغط «متابعة التقديم»."
            )
            if not resumed:
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف قبل تسجيل الدخول.")
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
            human_sleep(2.0, 3.5, control)
            if not self.ensure_no_captcha(page, control):
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        for sel in CSS_SELECTORS["closed_indicators"]:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    return SubmitResult(task.project_url, self.platform_key, "failed", "الطلب مغلق على خمسات.")
            except Exception:
                continue

        details_loc = first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=4000)
        submit_loc = first_visible_locator(page, CSS_SELECTORS["submit_button"], timeout_ms=4000)
        if not details_loc:
            return SubmitResult(
                task.project_url,
                self.platform_key,
                "failed",
                "لم يتم العثور على مربع إضافة العرض في طلب خمسات. تأكد من تسجيل الدخول وأن لديك خدمة مفعّلة في خمسات.",
            )

        # تعبئة الحقول الاختيارية (السعر/المدة) إن كانت موجودة في النموذج
        dur_loc = first_visible_locator(page, CSS_SELECTORS["duration_input"], timeout_ms=1000)
        cost_loc = first_visible_locator(page, CSS_SELECTORS["cost_input"], timeout_ms=1000)
        if dur_loc:
            human_fill_input(dur_loc, str(int(task.duration_days)), control)
        if cost_loc:
            human_fill_input(cost_loc, str(int(round(task.price))), control)

        control.add_log(f"[خمسات] كتابة عرضك على الطلب: {task.project_title}")
        human_fill_textarea(details_loc, task.proposal_text.strip(), control)
        if control.is_stopped():
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if submit_loc:
            try:
                submit_loc.scroll_into_view_if_needed()
            except Exception:
                pass

        if task.mode != "auto_submit":
            control.add_log(f"✅ [خمسات — تعبئة فقط] تمت كتابة عرضك على «{task.project_title}». راجعه واضغط إرسال بنفسك.", level="success")
            return SubmitResult(task.project_url, self.platform_key, "filled", "تمت التعبئة للمراجعة اليدوية (Fill-Only).")

        if not submit_loc:
            return SubmitResult(task.project_url, self.platform_key, "failed", "لم يُعثر على زر الإرسال في خمسات.")

        control.add_log("[خمسات — إرسال تلقائي] جاري إرسال العرض...")
        submit_loc.click()
        time.sleep(3.5)

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        err_loc = first_visible_locator(page, CSS_SELECTORS["error_alerts"], timeout_ms=2000)
        if err_loc and (err_loc.inner_text() or "").strip():
            return SubmitResult(task.project_url, self.platform_key, "failed", f"رفض خمسات الإرسال: {err_loc.inner_text().strip()[:200]}")

        control.add_log(f"🚀 [خمسات — تم الإرسال] تم إرسال عرضك على «{task.project_title}» بنجاح.", level="success")
        return SubmitResult(task.project_url, self.platform_key, "submitted", "تم إرسال العرض تلقائياً بنجاح.")
