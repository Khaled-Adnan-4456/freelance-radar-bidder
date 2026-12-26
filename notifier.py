"""
وحدة إشعارات تيليجرام الاختيارية.
ترسل تنبيهاً فورياً عند رصد فرصة جديدة تتجاوز نسبة التطابق المحددة (الافتراضي 80%).
"""

from __future__ import annotations

import html
from typing import Any

import requests

from config import PLATFORMS, load_runtime_settings


def _send_raw_telegram(bot_token: str, chat_id: str, html_text: str) -> tuple[bool, str]:
    token = bot_token.strip()
    cid = str(chat_id).strip()
    if not token or not cid:
        return False, "بيانات بوت تيليجرام (Token أو Chat ID) غير مكتملة."

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": cid,
        "text": html_text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        resp = requests.post(url, json=payload, timeout=15)
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code == 200 and data.get("ok"):
            return True, "تم إرسال إشعار تيليجرام بنجاح."
        err_desc = data.get("description") or f"HTTP {resp.status_code}"
        return False, f"فشل إرسال إشعار تيليجرام: {err_desc}"
    except Exception as exc:
        return False, f"خطأ أثناء الاتصال بتيليجرام: {exc}"


def send_telegram_alert(project: dict[str, Any]) -> tuple[bool, str]:
    """
    إرسال تنبيه فوري لفرصة عالية التطابق (>= 80% افتراضياً).
    لا يتوقف التطبيق عند أي خطأ؛ يرجع (نجاح/فشل، رسالة توضيحية).
    """
    settings = load_runtime_settings()
    if not settings.get("telegram_enabled"):
        return False, "تنبيهات تيليجرام معطلة في الإعدادات."

    min_score = int(settings.get("telegram_min_score", 80))
    score = int(project.get("match_score", 0) or 0)
    if score < min_score:
        return False, f"نسبة التطابق ({score}%) أقل من حد التنبيه ({min_score}%)."

    platform_key = project.get("platform", "")
    platform_name = PLATFORMS.get(platform_key, {}).get("name_ar", platform_key)

    title = html.escape(str(project.get("title", "مشروع جديد")))
    reason = html.escape(str(project.get("match_reason", "")))
    budget = html.escape(str(project.get("budget_text") or "غير محددة"))
    pub_time = html.escape(str(project.get("published_at_text") or "حديثاً"))
    bids = int(project.get("bids_count", 0) or 0)
    url = html.escape(str(project.get("project_url", "")))

    message = (
        f"🎯 <b>فرصة جديدة عالية التطابق ({score}%)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📌 <b>العنوان:</b> {title}\n"
        f"🌐 <b>المنصة:</b> {html.escape(platform_name)}\n"
        f"💰 <b>الميزانية:</b> {budget}\n"
        f"📊 <b>العروض:</b> {bids} | ⏱ <b>النشر:</b> {pub_time}\n"
        f"💡 <b>سبب التطابق:</b> {reason}\n\n"
        f"🔗 <a href=\"{url}\">فتح المشروع مباشرة</a>"
    )
    return _send_raw_telegram(
        settings.get("telegram_bot_token", ""),
        settings.get("telegram_chat_id", ""),
        message,
    )


def send_test_message(bot_token: str, chat_id: str) -> tuple[bool, str]:
    """إرسال رسالة اختبارية من تبويب الإعدادات للتأكد من عمل البوت."""
    msg = (
        "✅ <b>اختبار ناجح — الراصد والمُقدِّم الذكي</b>\n"
        "سيتم إرسال إشعار فوري هنا فور رصد أي فرصة عمل حر تتجاوز نسبة التطابق المحددة."
    )
    return _send_raw_telegram(bot_token, chat_id, msg)
