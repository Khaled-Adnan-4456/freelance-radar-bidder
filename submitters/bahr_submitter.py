"""
وحدة التقديم الذكي على منصة بحر السعودية (Bahr.sa Submitter).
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
# محددات CSS لنموذج التقديم في بحر (مفصولة هنا لسهولة الصيانة)
# =============================================================================
CSS_SELECTORS: dict[str, list[str]] = {
    "login_indicators": [
        "a[href*='/login']",
        "button:has-text('تسجيل الدخول')",
        ":text('سجّل دخولك')",
        ":text('تسجيل الدخول')",
    ],
    # زر فتح نموذج تقديم العرض (في بعض صفحات بحر يكون النموذج داخل نافذة أو خطوة)
    "open_bid_button": [
        "button:has-text('تقديم عرض')",
        "button:has-text('قدم عرضك')",
        "a:has-text('تقديم عرض')",
    ],
    "duration_input": [
        "input[name='duration']",
        "input[name='deliveryDuration']",
        "input[name='days']",
        "input[name='period']",
        "input[placeholder*='مدة']",
        "input[placeholder*='أيام']",
    ],
    "cost_input": [
        "input[name='amount']",
        "input[name='price']",
        "input[name='cost']",
        "input[name='budget']",
        "input[placeholder*='ريال']",
        "input[placeholder*='قيمة']",
    ],
    "details_textarea": [
        "textarea[name='description']",
        "textarea[name='proposal']",
        "textarea[name='coverLetter']",
        "textarea[name='details']",
        "textarea",
    ],
    "submit_button": [
        "button[type='submit']:has-text('تقديم')",
        "button[type='submit']:has-text('إرسال العرض')",
        "button[type='submit']:has-text('أرسل')",
        "form button[type='submit']",
    ],
    "error_alerts": [
        "[role='alert']",
        ".Toastify__toast--error",
        ".text-red-500",
        ".text-danger",
    ],
}


class BahrSubmitter(BaseSubmitter):
    platform_key = "bahr"
    platform_name_ar = "بحر"

    def _is_login_required(self, page) -> bool:
        url_lower = (page.url or "").lower()
        if "/login" in url_lower or "auth" in url_lower or "nafath" in url_lower:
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
        control.add_log(f"[بحر] فتح المشروع: {task.project_title}")
        try:
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            return SubmitResult(task.project_url, self.platform_key, "failed", f"فشل تحميل صفحة المشروع في بحر: {exc}")

        if not human_sleep(3.0, 4.5, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف أثناء التحقق.")

        if self._is_login_required(page):
            resumed = control.request_manual_intervention(
                "مطلوب تسجيل الدخول إلى حسابك في منصة «بحر» داخل نافذة المتصفح. "
                "سجّل الدخول يدوياً ثم اضغط «متابعة التقديم»."
            )
            if not resumed:
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف قبل تسجيل الدخول.")
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
            human_sleep(3.0, 4.5, control)
            if not self.ensure_no_captcha(page, control):
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        # النقر على زر "تقديم عرض" إن كان النموذج لا يظهر إلا بعد الضغط عليه
        if not first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=1500):
            open_btn = first_visible_locator(page, CSS_SELECTORS["open_bid_button"], timeout_ms=3000)
            if open_btn:
                open_btn.click()
                human_sleep(2.0, 3.0, control)
                if self._is_login_required(page):
                    resumed = control.request_manual_intervention(
                        "حولتك منصة «بحر» إلى تسجيل الدخول. سجّل الدخول يدوياً ثم اضغط «متابعة التقديم»."
                    )
                    if not resumed:
                        return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        duration_loc = first_visible_locator(page, CSS_SELECTORS["duration_input"], timeout_ms=4000)
        cost_loc = first_visible_locator(page, CSS_SELECTORS["cost_input"], timeout_ms=4000)
        details_loc = first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=4000)
        submit_loc = first_visible_locator(page, CSS_SELECTORS["submit_button"], timeout_ms=4000)

        if not details_loc:
            return SubmitResult(
                task.project_url,
                self.platform_key,
                "failed",
                "لم يتم العثور على نموذج تقديم العرض في بحر. تأكد من تسجيل الدخول وتفعيل حساب المستقل، أو راجع CSS_SELECTORS في bahr_submitter.py.",
            )

        control.add_log(
            f"[بحر] تعبئة العرض: المدة {int(task.duration_days)} أيام | القيمة المدخلة {int(round(task.price))} "
            "(تحقق من عملة المنصة بالريال قبل الإرسال)"
        )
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
            control.add_log(f"✅ [بحر — تعبئة فقط] تمت تعبئة الحقول لمشروع «{task.project_title}». راجع المبلغ بالريال واضغط إرسال بنفسك.", level="success")
            return SubmitResult(task.project_url, self.platform_key, "filled", "تمت التعبئة للمراجعة اليدوية (Fill-Only).")

        if not submit_loc:
            return SubmitResult(task.project_url, self.platform_key, "failed", "لم يُعثر على زر الإرسال في بحر.")

        control.add_log("[بحر — إرسال تلقائي] جاري إرسال العرض...")
        submit_loc.click()
        time.sleep(3.5)

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        err_loc = first_visible_locator(page, CSS_SELECTORS["error_alerts"], timeout_ms=2000)
        if err_loc and (err_loc.inner_text() or "").strip():
            return SubmitResult(task.project_url, self.platform_key, "failed", f"تنبيه خطأ في بحر: {err_loc.inner_text().strip()[:200]}")

        control.add_log(f"🚀 [بحر — تم الإرسال] تم إرسال عرضك على «{task.project_title}» بنجاح.", level="success")
        return SubmitResult(task.project_url, self.platform_key, "submitted", "تم إرسال العرض تلقائياً بنجاح.")
