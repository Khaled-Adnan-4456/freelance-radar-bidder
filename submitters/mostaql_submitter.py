"""
وحدة التقديم الذكي على منصة مستقل (Mostaql Submitter).
جميع محددات CSS مفصولة في أعلى الملف لسهولة التحديث والصيانة.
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
# محددات CSS الخاصة بنموذج التقديم في مستقل (مفصولة هنا لسهولة الصيانة)
# =============================================================================
CSS_SELECTORS: dict[str, list[str]] = {
    # مؤشرات الحاجة لتسجيل الدخول
    "login_indicators": [
        "a[href*='/login'].btn",
        "a[href*='accounts.hsoub.com/login']",
        "form[action*='login']",
        ".btn:has-text('سجّل دخولك')",
        "a:has-text('تسجيل الدخول')",
    ],
    # مؤشرات أن المشروع مغلق أو تم التقديم عليه مسبقاً
    "closed_indicators": [
        ".label-prj-closed",
        ".label-prj-complete",
        ":text('المشروع مغلق')",
        ":text('لم يعد المشروع مفتوحاً')",
    ],
    "already_bid_indicators": [
        ":text('لقد أضفت عرضك')",
        ":text('تعديل العرض')",
        "a[href*='/bid/edit']",
    ],
    # حقول نموذج إضافة العرض (مطابقة لقواعد التحقق الفعلية في مستقل)
    "period_input": [
        "form#addBidForm input[name='period']",
        "input[name='period']",
        "#bid__period",
    ],
    "cost_input": [
        "form#addBidForm input[name='cost']",
        "input[name='cost']",
        "#bid__cost",
    ],
    "details_textarea": [
        "form#addBidForm textarea[name='details']",
        "textarea[name='details']",
        "#bid__details",
    ],
    "submit_button": [
        "form#addBidForm button[type='submit']",
        "form[action*='bid'] button[type='submit']",
        "button[type='submit']:has-text('أضف عرضك')",
        "button[type='submit']:has-text('أضف العرض')",
    ],
    "error_alerts": [
        ".alert-danger",
        ".help-block.text-danger",
        ".invalid-feedback",
    ],
}


class MostaqlSubmitter(BaseSubmitter):
    platform_key = "mostaql"
    platform_name_ar = "مستقل"

    def _is_login_required(self, page) -> bool:
        url_lower = (page.url or "").lower()
        if "/login" in url_lower or "accounts.hsoub.com" in url_lower:
            return True
        # إذا كان حقل العرض موجوداً فالمستخدم مسجل دخوله بالفعل
        if first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=1500):
            return False
        # التحقق من زر دعوة لتسجيل الدخول داخل قسم العرض
        for sel in ("a[href*='/login'].btn", "a[href*='accounts.hsoub.com/login']"):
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
        control.add_log(f"[مستقل] فتح المشروع: {task.project_title}")
        try:
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
        except Exception as exc:
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="failed",
                message=f"فشل تحميل صفحة المشروع في مستقل: {exc}",
            )

        if not human_sleep(2.0, 3.5, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        # 1. التحقق من CAPTCHA / Cloudflare
        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف أثناء التحقق.")

        # 2. التحقق من تسجيل الدخول
        if self._is_login_required(page):
            resumed = control.request_manual_intervention(
                "مطلوب تسجيل الدخول إلى حسابك في منصة «مستقل» داخل نافذة المتصفح. "
                "سجّل الدخول يدوياً (سيتم حفظ الجلسة تلقائياً في browser_profile/) ثم اضغط «متابعة التقديم»."
            )
            if not resumed:
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف قبل تسجيل الدخول.")
            page.goto(task.project_url, wait_until="domcontentloaded", timeout=45000)
            human_sleep(2.0, 3.5, control)
            if not self.ensure_no_captcha(page, control):
                return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف.")

        # 3. التحقق من حالة المشروع أو التقديم المسبق على الموقع نفسه
        if self._has_any_indicator(page, CSS_SELECTORS["already_bid_indicators"]):
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="skipped_duplicate",
                message="سبق لك إضافة عرض على هذا المشروع داخل منصة مستقل.",
            )
        if self._has_any_indicator(page, CSS_SELECTORS["closed_indicators"]):
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="failed",
                message="المشروع مغلق ولم يعد يستقبل عروضاً.",
            )

        # 4. العثور على حقول نموذج العرض
        period_loc = first_visible_locator(page, CSS_SELECTORS["period_input"], timeout_ms=4000)
        cost_loc = first_visible_locator(page, CSS_SELECTORS["cost_input"], timeout_ms=4000)
        details_loc = first_visible_locator(page, CSS_SELECTORS["details_textarea"], timeout_ms=4000)
        submit_loc = first_visible_locator(page, CSS_SELECTORS["submit_button"], timeout_ms=4000)

        if not (period_loc and cost_loc and details_loc):
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="failed",
                message=(
                    "لم يتم العثور على حقول نموذج العرض في مستقل. "
                    "تأكد أنك مسجل الدخول وأن المشروع مفتوح، أو راجع CSS_SELECTORS في mostaql_submitter.py."
                ),
            )

        if len(task.proposal_text.strip()) < 200:
            control.add_log(
                "⚠️ تنبيه: منصة مستقل تشترط أن لا يقل نص العرض عن 200 حرف.",
                level="warning",
            )

        # 5. تعبئة الحقول بمحاكاة بشرية وفواصل 2-5 ثوانٍ
        control.add_log(
            f"[مستقل] تعبئة العرض: المدة {int(task.duration_days)} أيام | السعر ${int(round(task.price))}"
        )
        human_fill_input(period_loc, str(int(task.duration_days)), control)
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

        # 6. الوضع الآمن: التعبئة للمراجعة فقط (Fill-Only)
        if task.mode != "auto_submit":
            control.add_log(
                f"✅ [مستقل — تعبئة فقط] تمت تعبئة جميع الحقول لمشروع «{task.project_title}». "
                f"راجعه في المتصفح واضغط «أضف عرضك» بنفسك.",
                level="success",
            )
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="filled",
                message="تمت التعبئة للمراجعة اليدوية (Fill-Only).",
            )

        # 7. وضع الإرسال التلقائي (Auto-Submit)
        if not submit_loc:
            return SubmitResult(
                project_url=task.project_url,
                platform=self.platform_key,
                status="failed",
                message="تمت تعبئة الحقول لكن لم يُعثر على زر الإرسال.",
            )

        control.add_log(f"[مستقل — إرسال تلقائي] جاري الضغط على زر إرسال العرض...")
        submit_loc.click()
        time.sleep(3.5)

        if not self.ensure_no_captcha(page, control):
            return SubmitResult(task.project_url, self.platform_key, "cancelled", "تم الإيقاف بعد التحقق.")

        # فحص وجود رسائل خطأ في التحقق (مثل منع الروابط أو أقل من 200 حرف)
        err_loc = first_visible_locator(page, CSS_SELECTORS["error_alerts"], timeout_ms=2000)
        if err_loc:
            err_txt = (err_loc.inner_text() or "").strip()
            if err_txt:
                return SubmitResult(
                    project_url=task.project_url,
                    platform=self.platform_key,
                    status="failed",
                    message=f"رفض نموذج مستقل الإرسال: {err_txt[:220]}",
                )

        control.add_log(
            f"🚀 [مستقل — تم الإرسال] تم إرسال عرضك على «{task.project_title}» بنجاح.",
            level="success",
        )
        return SubmitResult(
            project_url=task.project_url,
            platform=self.platform_key,
            status="submitted",
            message="تم إرسال العرض تلقائياً بنجاح.",
        )
