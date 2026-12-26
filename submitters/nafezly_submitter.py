"""
وحدة التقديم الذكي على منصة نفذلي (Nafezly Submitter).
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
# محددات CSS الخاصة بنموذج التقديم في نفذلي (مفصولة هنا لسهولة الصيانة)
# =============================================================================
CSS_SELECTORS: dict[str, list[str]] = {
    # مؤشرات الحاجة لتسجيل الدخول في نفذلي
    "login_indicators": [
        "#main-content a[href='/login']",
        "a[href='https://nafezly.com/login']",
        "form[action*='/login']",
    ],
    # مؤشرات أن المشروع مغلق أو تم التقديم عليه
    "closed_indicators": [
        ":text('المشروع مغلق')",
        ":text('تم إغلاق المشروع')",
        ":text('انتهى وقت التقديم')",
    ],
    "already_bid_indicators": [
        ":text('تم تقديم عرضك')",
        ":text('تعديل عرضك')",
        "form[action*='offer-update']",
    ],
    # حقول نموذج إضافة العرض (محددات متعددة لمرونة عالية مع تحديثات الواجهة)
    "duration_input": [
        "form[action*='offer'] input[name='duration']",
        "form[action*='offer'] input[name='days']",
        "form[action*='offer'] input[name='period']",
        "input[name='duration']",
        "input[name='delivery_time']",
        "input[name='days']",
        "#duration",
    ],
    "cost_input": [
        "form[action*='offer'] input[name='amount']",
        "form[action*='offer'] input[name='cost']",
        "form[action*='offer'] input[name='price']",
        "input[name='amount']",
        "input[name='cost']",
        "input[name='price']",
        "#amount",
        "#cost",
    ],
    "details_textarea": [
        "form[action*='offer'] textarea[name='description']",
        "form[action*='offer'] textarea[name='details']",
        "form[action*='offer'] textarea[name='content']",
        "textarea[name='description']",
        "textarea[name='details']",
        "textarea[name='offer']",
        "textarea[name='content']",
    ],
    "submit_button": [
        "form[action*='offer'] button[type='submit']",
        "button[type='submit']:has-text('أضف عرضك')",
        "button[type='submit']:has-text('تقديم العرض')",
        "button[type='submit']:has-text('إرسال العرض')",
        "button[type='submit']:has-text('أضف العرض')",
    ],
    "error_alerts": [
        ".alert-danger",
        ".invalid-feedback",
        ".text-danger",
    ],
}


class NafezlySubmitter(BaseSubmitter):
    platform_key = "nafezly"
    platform_name_ar = "نفذلي"

    def _is_login_required(self, page) -> bool:
        if "/login" in (page.url or "").lower():
            return True
        if first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=1500):
            return False
        for sel in CSS_SELECTORS["login_indicators"]:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    return True
            except Exception:
                continue
        return False

    def _has_any_indicator(self, page, selectors: list[str]) -> bool:
        for sel in selectors:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    return True
            except Exception:
                continue
        return False

    def submit_bid(self, page, task: BidTask, control: BiddingSessionControl) -> SubmitResult:
        control.add_log(f"[نفذلي] فتح المشروع: {task.project_title}")
        try:
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="failed",
                message=f"فشل تحميل صفحة المشروع في نفذلي: {exc}",
            )

        if not human_sleep(2.0, 3.5, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        # 1. فحص CAPTCHA
        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف أثناء التحقق.")

        # 2. فحص تسجيل الدخول
        if self._is_login_required(page):
            resumed = control.request_manual_intervention(
                "مطلوب تسجيل الدخول إلى حسابك في منصة «نفذلي» داخل نافذة المتصفح. "
                "سجّل الدخول يدوياً (سيتم حفظ الجلسة في browser_profile/) ثم اضغط «متابعة التقديم»."
            )
            if not resumed:
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف قبل تسجيل الدخول.")
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
            human_sleep(2.0, 3.5, control)
            if not self.ensure_no_captcha(page, control):
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        # 3. فحص التقديم المسبق أو إغلاق المشروع
        if self._has_any_indicator(page, CSS_SELECTORS["already_bid_indicators"]):
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="skipped_duplicate",
                message="سبق لك تقديم عرض على هذا المشروع في نفذلي.",
            )
        if self._has_any_indicator(page, CSS_SELECTORS["closed_indicators"]):
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="failed",
                message="المشروع مغلق حالياً على نفذلي.",
            )

        # 4. البحث عن حقول نموذج العرض
        duration_loc = first_visible_locator(page, CSS_SELECTORS["duration_input"], timeout_ms=4000)
        cost_loc = first_visible_locator(page, CSS_SELECTORS["cost_input"], timeout_ms=4000)
        details_loc = first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=4000)
        submit_loc = first_visible_locator(page, CSS_SELECTORS["submit_button"], timeout_ms=4000)

        if not (duration_loc and cost_loc and details_loc):
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="failed",
                message=(
                    "لم يتم العثور على حقول نموذج العرض في نفذلي. "
                    "تأكد أن حسابك مسجل الدخول ومفعّل للتقديم، أو حدّث CSS_SELECTORS في nafezly_submitter.py."
                ),
            )

        # 5. تعبئة الحقول بمحاكاة بشرية
        control.add_log(
            f"[نفذلي] تعبئة العرض: المدة {int(task.duration_days)} أيام | السعر ${int(round(task.price))}"
        )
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

        # 6. الوضع الآمن: Fill-Only
        if task.mode != "auto_submit":
            control.add_log(
                f"✅ [نفذلي — تعبئة فقط] تمت تعبئة جميع الحقول لمشروع «{task.project_title}». "
                f"راجعه في المتصفح واضغط زر الإرسال بنفسك.",
                level="success",
            )
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="filled",
                message="تمت التعبئة للمراجعة اليدوية (Fill-Only).",
            )

        # 7. وضع الإرسال التلقائي: Auto-Submit
        if not submit_loc:
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="failed",
                message="تمت تعبئة الحقول لكن لم يُعثر على زر الإرسال في نفذلي.",
            )

        control.add_log("[نفذلي — إرسال تلقائي] جاري إرسال العرض...")
        submit_loc.click()
        time.sleep(3.5)

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف بعد التحقق.")

        err_loc = first_visible_locator(page, CSS_SELECTORS["error_alerts"], timeout_ms=2000)
        if err_loc:
            err_txt = (err_loc.inner_text() or "").strip()
            if err_txt:
                return SubmitResult(
                    project_url=task.project_url,
                    platform=self.platform_key,
                    status="failed",
                    message=f"رفض نموذج نفذلي الإرسال: {err_txt[:220]}",
                )

        control.add_log(
            f"🚀 [نفذلي — تم الإرسال] تم إرسال عرضك على «{task.project_title}» بنجاح.",
            level="success",
        )
        return SubmitResult(
            project_url=task.project_url,
            platform=self.platform_key,
            status="submitted",
            message="تم إرسال العرض تلقائياً بنجاح.",
        )
