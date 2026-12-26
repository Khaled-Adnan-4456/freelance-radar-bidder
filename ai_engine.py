"""
محرك الذكاء الاصطناعي والتقييم وتوليد العروض (AI Engine).
- فلترة أولية سريعة بالكلمات المفتاحية بدون تكرار احتساب المترادفات الإملائية.
- تقييم ذكي عبر Gemini API مع وضع احتياطي تلقائي بالكلمات المفتاحية عند غياب المفتاح.
- اختيار رابط نموذج العمل الأنسب من profile.json مع منع إدراج الروابط التجريبية الوهمية.
- توليد عرض عربي فريد، طبيعي، وسليم نحوياً مع اقتراح السعر والمدة بالأيام.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from config import (
    DOMAIN_KEYWORDS,
    EXCLUDE_KEYWORDS,
    PLATFORMS,
    get_enabled_domains,
    load_profile,
    load_runtime_settings,
)

# =============================================================================
# أدوات تطبيع النص العربي والقواعد اللغوية
# =============================================================================
_ARABIC_DIACRITICS_RE = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")

_TITLE_PREFIX_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*مطلوب\s+(?:مبرمج|مطور|مهندس|مصمم|معلق\s+صوتي|خبير|شخص|مستقل)\s+(?:لـ?|لتنفيذ|لعمل|لبرمجة|لتصميم|لإنشاء|لانشاء|لبناء)\s*"),
    re.compile(r"^\s*مطلوب\s+(?:مبرمج|مطور|مهندس|مصمم|خبير|شخص|مستقل)\s+"),
    re.compile(r"^\s*مطلوب\s+"),
    re.compile(r"^\s*(?:أبحث|ابحث|نبحث)\s+عن\s+(?:مبرمج|مطور|مهندس|مصمم|خبير|شخص|مستقل)?\s*(?:لـ?|لتنفيذ|لبرمجة|لإنشاء|لانشاء|لتصميم)?\s*"),
    re.compile(r"^\s*(?:أحتاج|احتاج|نحتاج)\s+(?:إلى|الى)?\s*(?:مبرمج|مطور|مصمم|خبير)?\s*"),
)


def normalize_text(text: str) -> str:
    """توحيد الحروف العربية والإنجليزية لتسهيل المطابقة الدقيقة."""
    if not text:
        return ""
    cleaned = _ARABIC_DIACRITICS_RE.sub("", text.lower())
    cleaned = (
        cleaned.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
        .replace("ؤ", "و")
        .replace("ئ", "ي")
    )
    return re.sub(r"\s+", " ", cleaned).strip()


def format_arabic_days(days: int) -> str:
    """صياغة عدد الأيام بلغة عربية سليمة نحوياً (يوم واحد / يومين / 5 أيام / 14 يوماً)."""
    d = max(1, int(days))
    if d == 1:
        return "يوم واحد"
    if d == 2:
        return "يومين"
    if 3 <= d <= 10:
        return f"{d} أيام"
    return f"{d} يوماً"


def clean_project_subject(title: str) -> str:
    """تحويل عنوان الإعلان ('مطلوب مبرمج لإنشاء بوت...') إلى عبارة موضوع طبيعية للعرض."""
    cleaned = re.sub(r"\s+", " ", (title or "").strip())
    # إزالة علامات التنصيص المتداخلة لمنع «...«...»...»
    cleaned = cleaned.replace("«", '"').replace("»", '"')
    for pat in _TITLE_PREFIX_PATTERNS:
        updated = pat.sub("", cleaned, count=1).strip(" :-–—،.")
        if updated != cleaned and len(updated) >= 6:
            cleaned = updated
            break
    return cleaned or "هذا المشروع"


def is_placeholder_url(url: str) -> bool:
    """التحقق مما إذا كان الرابط تجريبياً/وهمياً يمنع إدراجه في نص العرض."""
    u = (url or "").strip().lower()
    if not u:
        return True
    return any(marker in u for marker in ("example.com", "your-username", "localhost", "127.0.0.1"))


def _project_age_hours(published_at_utc: str) -> float | None:
    if not published_at_utc:
        return None
    try:
        dt = datetime.fromisoformat(published_at_utc.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - dt
        return max(0.0, delta.total_seconds() / 3600.0)
    except ValueError:
        return None


def _extract_days_from_duration(duration_text: str) -> int | None:
    if not duration_text:
        return None
    norm = normalize_text(duration_text)
    nums = re.findall(r"\d+", norm)
    if "يوم واحد" in norm or norm.strip() == "يوم":
        return 1
    if "يومان" in norm or "يومين" in norm:
        return 2
    if "اسبوع واحد" in norm or norm.strip() == "اسبوع":
        return 7
    if "اسبوعان" in norm or "اسبوعين" in norm:
        return 14
    if "شهر" in norm and not nums:
        return 30
    if nums:
        val = int(nums[0])
        if "اسبوع" in norm or "اسابيع" in norm:
            return min(val * 7, 60)
        if "شهر" in norm or "اشهر" in norm:
            return min(val * 30, 90)
        return max(1, min(val, 60))
    return None


def _extract_json_block(raw_text: str) -> dict[str, Any]:
    """استخراج كائن JSON من رد النموذج حتى لو كان مغلفاً بـ Markdown."""
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


# =============================================================================
# عميل Gemini API (google-genai الحديث)
# =============================================================================
def _get_gemini_client(api_key: str):
    if not api_key:
        return None
    try:
        from google import genai
    except ImportError:
        return None
    return genai.Client(api_key=api_key)


def test_gemini_connection(api_key: str | None = None, model: str | None = None) -> tuple[bool, str]:
    """اختبار اتصال Gemini API من صفحة الإعدادات."""
    settings = load_runtime_settings()
    key = (api_key if api_key is not None else settings["gemini_api_key"]).strip()
    mdl = (model or settings["gemini_model"]).strip()
    if not key:
        return False, "لم يتم إدخال مفتاح Gemini API."
    client = _get_gemini_client(key)
    if client is None:
        return False, "مكتبة google-genai غير مثبتة. نفّذ: pip install google-genai"
    try:
        resp = client.models.generate_content(
            model=mdl,
            contents="أجب بكلمة واحدة فقط: متصل",
        )
        reply = (resp.text or "").strip()
        return True, f"الاتصال ناجح مع النموذج ({mdl}): {reply}"
    except Exception as exc:
        return False, f"فشل الاتصال بـ Gemini API: {exc}"


# =============================================================================
# 1) الفلترة والتقييم السريع بالكلمات المفتاحية (يعمل دائماً كفلتر أولي واحتياطي)
# =============================================================================
def keyword_evaluate(
    project: dict[str, Any],
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    تقييم سريع بالكلمات المفتاحية (0 - 100) بدون تكرار احتساب الكلمات المتطابقة بعد التطبيع،
    مع مراعاة المجالات المفعّلة، استبعاد المشاريع الضخمة أو خارج المجال، وحداثة النشر وقلة العروض.
    """
    prof = profile or load_profile()
    enabled_domains = get_enabled_domains(prof)
    priority = prof.get("opportunity_priority", {})
    max_age_hours = float(priority.get("max_age_hours", 2))
    max_bids = int(priority.get("max_bids", 15))

    skills_str = " ".join(project.get("skills") or [])
    raw_blob = " ".join(
        [
            project.get("title", ""),
            project.get("brief", ""),
            project.get("full_description", ""),
            skills_str,
        ]
    )
    norm_blob = normalize_text(raw_blob)
    norm_title = normalize_text(project.get("title", ""))

    # 1. فحص كلمات الاستبعاد والمشاريع الضخمة أو غير التقنية
    matched_excludes: list[str] = []
    seen_excl: set[str] = set()
    for kw in EXCLUDE_KEYWORDS:
        nkw = normalize_text(kw)
        if nkw and nkw not in seen_excl and nkw in norm_blob:
            seen_excl.add(nkw)
            matched_excludes.append(kw)

    # 2. حساب نقاط كل مجال مفعّل (مع منع تكرار احتساب المترادفات الإملائية مثل أتمتة/اتمتة)
    domain_scores: dict[str, int] = {}
    domain_hits: dict[str, list[str]] = {}
    for domain_key in enabled_domains:
        kw_groups = DOMAIN_KEYWORDS.get(domain_key, {})
        pts = 0
        hits: list[str] = []
        seen_norm: set[str] = set()
        for kw in kw_groups.get("high", []):
            nkw = normalize_text(kw)
            if nkw and nkw not in seen_norm and nkw in norm_blob:
                seen_norm.add(nkw)
                pts += 24 if nkw in norm_title else 18
                hits.append(kw)
        for kw in kw_groups.get("medium", []):
            nkw = normalize_text(kw)
            if nkw and nkw not in seen_norm and nkw in norm_blob:
                seen_norm.add(nkw)
                pts += 11 if nkw in norm_title else 7
                hits.append(kw)
        domain_scores[domain_key] = min(pts, 78)
        domain_hits[domain_key] = hits[:4]

    best_domain = "other"
    best_score = 0
    if domain_scores:
        best_domain = max(domain_scores, key=lambda k: domain_scores[k])
        best_score = domain_scores[best_domain]
        if best_score == 0:
            best_domain = "other"

    score = best_score
    reasons: list[str] = []
    is_too_complex = False

    if best_domain != "other":
        label = prof.get("domains", {}).get(best_domain, {}).get("label", best_domain)
        hits_txt = "، ".join(domain_hits.get(best_domain, [])[:3])
        reasons.append(f"يطابق مجال {label} ({hits_txt})")

    # 3. مكافآت الأولوية (حداثة النشر وقلة العروض) — تُضاف فقط عند وجود تطابق فعلي
    if best_score >= 18:
        age_h = _project_age_hours(project.get("published_at_utc", ""))
        if age_h is not None and age_h <= max_age_hours:
            score += 9
            reasons.append("منشور حديثاً")
        bids = int(project.get("bids_count", 0) or 0)
        if bids <= 5:
            score += 9
            reasons.append("منافسة منخفضة جداً")
        elif bids <= max_bids:
            score += 5
        elif bids > 25:
            score -= 10
            reasons.append("عروض مرتفعة")

        b_min = project.get("budget_min")
        b_max = project.get("budget_max")
        if b_min is not None and float(b_min) >= 1500:
            score -= 24
            is_too_complex = True
            reasons.append("ميزانية ضخمة توحي بنظام معقد")
        elif b_max is not None and 25 <= float(b_max) <= 600:
            score += 6

    # 4. خصم الاستبعادات (مع تشديد الخصم عند وجود أكثر من مؤشر استبعاد)
    if matched_excludes:
        penalty = 38 + min(24, (len(matched_excludes) - 1) * 14)
        score -= penalty
        is_too_complex = True
        reasons.append(f"يحتوي مؤشرات خارج النطاق ({matched_excludes[0]})")

    final_score = max(0, min(100, int(round(score))))
    if final_score < 20 and not reasons:
        reason_line = "خارج مجالاتك ومهاراتك المفعّلة حالياً."
    else:
        reason_line = " — ".join(reasons[:3]) + "."

    return {
        "domain": best_domain,
        "keyword_score": final_score,
        "match_score": final_score,
        "match_reason": reason_line,
        "is_too_complex": is_too_complex,
        "used_ai": False,
    }


# =============================================================================
# 2) التقييم الذكي عبر Gemini API (مع وضع احتياطي تلقائي)
# =============================================================================
def evaluate_project(
    project: dict[str, Any],
    profile: dict[str, Any] | None = None,
    *,
    force_ai: bool = False,
) -> dict[str, Any]:
    """
    يُجري أولاً فلترة سريعة بالكلمات المفتاحية، ثم يستخدم Gemini API لتقييم الفرص
    المرشحة وإعطاء نسبة تطابق دقيقة وسبب مختصر في سطر واحد.
    """
    prof = profile or load_profile()
    kw_res = keyword_evaluate(project, prof)

    settings = load_runtime_settings()
    api_key = settings["gemini_api_key"].strip()
    model = settings["gemini_model"].strip()

    if not api_key or (kw_res["keyword_score"] < 22 and not force_ai):
        return kw_res

    client = _get_gemini_client(api_key)
    if client is None:
        return kw_res

    enabled_domains = get_enabled_domains(prof)
    domains_summary = {
        k: prof["domains"][k]
        for k in enabled_domains
        if k in prof.get("domains", {})
    }

    prompt = f"""أنت مستشار ذكي لتقييم فرص العمل الحر لمستقل عربي.

ملف المستقل:
- المستوى: {prof.get('level', 'مبتدئ إلى متوسط')}
- الوصف: {prof.get('summary', '')}
- المشاريع المفضلة: {json.dumps(prof.get('target_project_scope', {}).get('prefer', []), ensure_ascii=False)}
- المشاريع المستبعدة: {json.dumps(prof.get('target_project_scope', {}).get('exclude', []), ensure_ascii=False)}
- المجالات والمهارات المفعّلة حالياً فقط: {json.dumps(domains_summary, ensure_ascii=False)}

تفاصيل المشروع المرصود:
- المنصة: {project.get('platform', '')}
- العنوان: {project.get('title', '')}
- الوصف: {(project.get('full_description') or project.get('brief') or '')[:1400]}
- الميزانية: {project.get('budget_text') or 'غير محددة'}
- المدة: {project.get('duration_text') or 'غير محددة'}
- عدد العروض: {project.get('bids_count', 0)}
- وقت النشر: {project.get('published_at_text') or 'غير محدد'}
- المهارات المطلوبة: {', '.join(project.get('skills') or []) or 'غير محددة'}

المطلوب:
قيّم مدى ملاءمة هذا المشروع لمستوى المستقل (مبتدئ إلى متوسط، مشاريع صغيرة إلى متوسطة واضحة وسريعة) ومجالاته المفعّلة فقط.
أرجع JSON صالحاً فقط بدون أي نص خارج JSON بالهيكل التالي:
{{
  "match_score": <رقم صحيح من 0 إلى 100>,
  "domain": "<أحد القيم: web_python | ai_data | ui_tech_content | voiceover | other>",
  "is_too_complex": <true أو false>,
  "match_reason": "<سطر عربي واحد مختصر وواضح (بحد أقصى 18 كلمة) يوضح سبب الملاءمة أو عدمها لمستوى المستقل>"
}}
"""
    try:
        resp = client.models.generate_content(model=model, contents=prompt)
        parsed = _extract_json_block(resp.text or "")
        ai_score = max(0, min(100, int(parsed.get("match_score", kw_res["keyword_score"]))))
        ai_domain = str(parsed.get("domain", kw_res["domain"]))
        if ai_domain not in {"web_python", "ai_data", "ui_tech_content", "voiceover", "other"}:
            ai_domain = kw_res["domain"]
        if ai_domain == "voiceover" and "voiceover" not in enabled_domains:
            ai_score = min(ai_score, 15)
        reason = str(parsed.get("match_reason", "")).strip() or kw_res["match_reason"]
        return {
            "domain": ai_domain,
            "keyword_score": kw_res["keyword_score"],
            "match_score": ai_score,
            "match_reason": reason,
            "is_too_complex": bool(parsed.get("is_too_complex", kw_res["is_too_complex"])),
            "used_ai": True,
        }
    except Exception:
        return kw_res


# =============================================================================
# 3) اختيار نموذج العمل الأنسب وتوليد العرض المخصص
# =============================================================================
def select_best_portfolio(
    project: dict[str, Any],
    profile: dict[str, Any] | None = None,
) -> dict[str, str]:
    """اختيار رابط نموذج العمل الأكثر صلة بالمشروع من profile.json."""
    prof = profile or load_profile()
    links = prof.get("portfolio_links") or []
    if not links:
        return {"title": "", "url": "", "description": "", "domain": "other"}

    proj_blob = normalize_text(
        " ".join(
            [
                project.get("title", ""),
                project.get("brief", ""),
                project.get("full_description", ""),
                " ".join(project.get("skills") or []),
            ]
        )
    )
    proj_domain = project.get("domain", "")

    best_item = links[0]
    best_score = -1
    for item in links:
        score = 0
        if item.get("domain") == proj_domain:
            score += 20
        for tag in item.get("tags", []):
            ntag = normalize_text(str(tag))
            if ntag and ntag in proj_blob:
                score += 12
        for word in normalize_text(item.get("title", "") + " " + item.get("description", "")).split():
            if len(word) >= 4 and word in proj_blob:
                score += 2
        if score > best_score:
            best_score = score
            best_item = item

    return {
        "title": str(best_item.get("title", "")),
        "url": str(best_item.get("url", "")),
        "description": str(best_item.get("description", "")),
        "domain": str(best_item.get("domain", "other")),
    }


def _estimate_price_and_days(
    project: dict[str, Any],
    profile: dict[str, Any],
) -> tuple[int, int]:
    """تقدير سعر منطقي وتنافسي ومدة تنفيذ بالأيام لمستوى مبتدئ إلى متوسط."""
    prefs = profile.get("proposal_preferences", {})
    min_bid = int(prefs.get("min_bid_usd", 25))
    max_bid = int(prefs.get("max_bid_usd", 450))

    b_min = project.get("budget_min")
    b_max = project.get("budget_max")

    if b_min is not None and b_max is not None and float(b_max) > 0:
        b_min_f, b_max_f = float(b_min), float(b_max)
        if b_max_f <= min_bid:
            # للمشاريع الصغيرة جداً (مثل 10 - 25$) نختار نقطة تنافسية داخل الميزانية
            mid = b_min_f + (b_max_f - b_min_f) * 0.65
            price = max(10, int(round(mid / 5.0) * 5))
            price = min(price, int(b_max_f))
        else:
            mid = b_min_f + (b_max_f - b_min_f) * 0.4
            price = int(round(mid / 5.0) * 5)
            price = max(min_bid, min(price, int(b_max_f)))
    elif b_min is not None and float(b_min) > 0:
        price = max(10, min(int(round(float(b_min))), max_bid))
    else:
        price = 75 if project.get("domain") in {"web_python", "ai_data"} else 45

    days = _extract_days_from_duration(project.get("duration_text", ""))
    if days is None:
        # محاولة التقاط مدة مذكورة داخل الوصف المختصر مثل "مدة التنفيذ يوم واحد"
        desc_days = _extract_days_from_duration(
            (project.get("full_description") or project.get("brief") or "")[:300]
        )
        if desc_days is not None:
            days = desc_days
        elif price <= 50:
            days = 3
        elif price <= 150:
            days = 5
        elif price <= 300:
            days = 8
        else:
            days = 12

    return max(10, price), max(1, min(days, 60))


def _detect_project_archetype(project: dict[str, Any]) -> str:
    """تحديد نوع المشروع الفعلي لكتابة خطة تنفيذ وسؤال تقني حقيقيين ومناسبين."""
    blob = normalize_text(
        " ".join(
            [
                project.get("title", ""),
                project.get("brief", ""),
                project.get("full_description", ""),
                " ".join(project.get("skills") or []),
            ]
        )
    )
    domain = project.get("domain", "")

    if domain == "voiceover" or any(k in blob for k in ("تعليق صوتي", "معلق صوتي", "كتب صوتي", "سرد وثائقي")):
        return "voiceover"
    if any(k in blob for k in ("تليجرام", "تيليجرام", "telegram", "ميني اب", "mini app")):
        return "telegram_bot"
    if any(k in blob for k in ("yolo", "opencv", "رؤيه حاسوب", "كشف كائنات", "تصنيف صور", "computer vision")):
        return "computer_vision"
    if any(k in blob for k in ("صفحه هبوط", "landing page", "متجر", "واتساب", "سله تسوق")):
        return "landing_store"
    if any(k in blob for k in ("اتمته", "سحب بيانات", "استخراج بيانات", "سكربت", "سكريبت", "بوت", "playwright", "selenium", "excel", "اكسل", "csv")):
        return "automation_scraping"
    if domain == "ai_data" or any(k in blob for k in ("ذكاء اصطناعي", "وكيل ذكاء", "llm", "gemini", "chatgpt", "streamlit", "تحليل بيانات", "تعلم الي")):
        return "ai_data"
    if any(k in blob for k in ("figma", "فيجما", "فيغما", "نموذج مبدئي", "wireframe", "واجهة مستخدم", "واجهات")):
        return "ui_figma"
    if domain == "ui_tech_content" or any(k in blob for k in ("تقرير تقني", "تقارير تقني", "توثيق", "مستند تقني")):
        return "tech_report"
    return "general_web"


_ARCHETYPE_COPY: dict[str, dict[str, str]] = {
    "telegram_bot": {
        "opening": "مرحباً بك، راجعت متطلبات مشروع {subject} ويمكنني تنفيذه لك ببايثون بكود نظيف ومستقر.",
        "plan": (
            "طريقة العمل التي أقترحها:\n"
            "- بناء هيكل البوت والأوامر/المهام المطلوبة مع ضبط الجدولة والفواصل الزمنية بدقة.\n"
            "- معالجة الأخطاء وحفظ الحالة لضمان استمرار العمل بدون توقف مفاجئ.\n"
            "- تجربة عملية مشتركة قبل التسليم مع ملف شرح مبسط لطريقة التشغيل والاستضافة."
        ),
        "question": "هل لديك بالفعل توكن البوت وتفاصيل المهام/السيناريو الدقيق الذي ترغب في أتمتته لنبدأ مباشرة؟",
    },
    "automation_scraping": {
        "opening": "أهلاً بك، اطّلعت على تفاصيل مشروع {subject}، ولدي خبرة عملية في بناء سكربتات الأتمتة ومعالجة البيانات ببايثون.",
        "plan": (
            "سأنفذ المشروع بخطوات واضحة:\n"
            "- تحليل خطوات الأتمتة أو مصادر البيانات المطلوبة وتحديد المخرجات الدقيقة.\n"
            "- تطوير السكربت ببايثون مع معالجة الحالات الاستثنائية وتنظيم المخرجات (ملف Excel/CSV أو قاعدة بيانات).\n"
            "- تسليم نسخة مجرّبة بالكامل مع إرشادات سهلة للتشغيل على جهازك خطوة بخطوة."
        ),
        "question": "هل تفضّل تشغيل الأداة من جهازك مباشرة بواجهة بسيطة أم كسكربت يعمل تلقائياً في الخلفية؟",
    },
    "landing_store": {
        "opening": "مرحباً بك، قرأت متطلبات {subject}، ويمكنني بناؤه بتصميم عصري سريع ومتجاوب تماماً مع الجوال والكمبيوتر.",
        "plan": (
            "خطة التنفيذ المقترحة:\n"
            "- تصميم وتطوير واجهة عربية (RTL) واضحة تبرز العرض والمنتجات وتسهّل خطوة الطلب.\n"
            "- التأكد من سرعة التحميل والتجاوب على مختلف الشاشات وتجربة سلة الطلب/النموذج بدقة.\n"
            "- عرض نسخة أولية للمعاينة وإجراء التعديلات المطلوبة قبل التسليم النهائي."
        ),
        "question": "هل المحتوى النصي والصور (أو الشعار والألوان المفضلة) جاهزة لديك لنبدأ في النسخة الأولية سريعاً؟",
    },
    "computer_vision": {
        "opening": "أهلاً بك، اطّلعت على مشروع {subject}، وأعمل بشكل عملي على مشاريع رؤية الحاسوب باستخدام OpenCV وYOLO وPython.",
        "plan": (
            "خطوات التنفيذ المقترحة:\n"
            "- تجهيز البيانات واختبار النموذج الأنسب لتحقيق توازن عملي بين الدقة وسرعة الاستجابة.\n"
            "- بناء كود منظم وقابل لإعادة التشغيل (مع واجهة عرض بسيطة بـ Streamlit عند الحاجة).\n"
            "- مشاركة نتائج الاختبار على عينات حقيقية وتوثيق خطوات التشغيل بوضوح."
        ),
        "question": "هل تتوفر لديك عينات من الصور أو الفيديوهات المطلوب معالجتها لتقييم حجم البيانات بدقة؟",
    },
    "ai_data": {
        "opening": "مرحباً بك، راجعت فكرة {subject} وفهمت الهدف منها، وأستطيع تنفيذها عملياً باستخدام Python وأدوات الذكاء الاصطناعي وتحليل البيانات.",
        "plan": (
            "خطة العمل:\n"
            "- تحديد المدخلات والمخرجات المتوقعة وبناء نموذج أولي سريع للتجربة.\n"
            "- ربط نموذج الذكاء الاصطناعي أو خط معالجة البيانات بواجهة واضحة وسهلة الاستخدام (مثل Streamlit أو Flask).\n"
            "- اختبار المخرجات بدقة وتسليم الكود مرتباً مع شرح مختصر للتشغيل والتعديل مستقبلاً."
        ),
        "question": "هل لديك عينة من البيانات أو سيناريو استخدام محدد تود أن نختبر عليه النسخة الأولى؟",
    },
    "ui_figma": {
        "opening": "أهلاً بك، اطّلعت على تفاصيل {subject}، ويمكنني إعداد نموذج مبدئي (Prototype/Wireframe) مرتب وواضح على Figma.",
        "plan": (
            "ما سأقدمه لك:\n"
            "- ترتيب تجربة المستخدم وتدفق الشاشات بشكل سلس ومناسب للغة العربية.\n"
            "- تصميم نموذج مبدئي تفاعلي قابل للمعاينة والتعليق بسهولة على Figma.\n"
            "- تسليم ملف منظّم بمكونات واضحة يسهل على المطورين تحويله إلى كود مباشرة."
        ),
        "question": "كم عدد الشاشات التقريبي المطلوب، وهل لديك أمثلة لصفحات تعجبك هويتها البصرية؟",
    },
    "tech_report": {
        "opening": "مرحباً بك، راجعت متطلبات {subject}، ويمكنني إعداده وتنسيقه بأسلوب تقني واضح ومنظّم وسهل القراءة.",
        "plan": (
            "خطوات الإعداد:\n"
            "- هيكلة المحاور والعناوين بشكل منطقي يغطي كافة النقاط المطلوبة بدقة.\n"
            "- صياغة تقنية سليمة وتنسيق احترافي يشمل الجداول والمخططات التوضيحية عند الحاجة.\n"
            "- مراجعة نهائية شاملة وتسليم الملف بالصيغة المطلوبة (Word / PDF)."
        ),
        "question": "هل يوجد قالب محدد أو عدد صفحات تقريبي مطلوب الالتزام به في التسليم النهائي؟",
    },
    "voiceover": {
        "opening": "أهلاً بك، اطّلعت على مشروع {subject}، وأقدم تعليقاً صوتياً نقياً بالعربية الفصحى وبنبرة متزنة تناسب السرد والمحتوى المطلوب.",
        "plan": (
            "آلية العمل:\n"
            "- قراءة النص وضبط التشكيل ومخارج الحروف بدقة قبل التسجيل.\n"
            "- تسجيل بجودة عالية خالية من الضوضاء مع هندسة صوتية نظيفة.\n"
            "- تسليم الملف الصوتي بالصيغة المطلوبة (WAV أو MP3) مع إمكانية تعديل أي جملة عند الحاجة."
        ),
        "question": "كم عدد كلمات النص تقريباً، وهل تفضّل نبرة وثائقية هادئة أم إلقاءً أكثر حيوية؟",
    },
    "general_web": {
        "opening": "مرحباً بك، اطّلعت على تفاصيل {subject} وفهمت المطلوب بوضوح، ويمكنني تنفيذه ببايثون وتقنيات الويب بأسلوب عملي وسريع.",
        "plan": (
            "خطوات التنفيذ:\n"
            "- مراجعة المتطلبات الأساسية معك والاتفاق على تفاصيل المخرجات.\n"
            "- بناء نسخة أولية تعمل فعلياً للمعاينة والتأكد من مطابقتها لتصورك.\n"
            "- إتمام التحسينات والتسليم النهائي مع شرح مبسط لطريقة التشغيل والاستخدام."
        ),
        "question": "هل تود مشاركة أي تفاصيل إضافية أو مثال مرجعي قريب مما تتصوره قبل البدء؟",
    },
}


def _fallback_proposal(
    project: dict[str, Any],
    profile: dict[str, Any],
    portfolio: dict[str, str],
    price: int,
    days: int,
    include_link: bool,
) -> dict[str, Any]:
    """توليد عرض عربي طبيعي، مخصص لنوع المشروع، وسليم نحوياً بدون نسخ خام أو روابط وهمية."""
    subject = clean_project_subject(project.get("title", ""))
    archetype = _detect_project_archetype(project)
    copy_pack = _ARCHETYPE_COPY.get(archetype, _ARCHETYPE_COPY["general_web"])
    platform = project.get("platform", "")
    min_chars = int(PLATFORMS.get(platform, {}).get("min_proposal_chars", 120))
    days_ar = format_arabic_days(days)

    raw_url = portfolio.get("url", "").strip()
    url_is_fake = is_placeholder_url(raw_url)
    portfolio_line = ""
    if portfolio.get("title"):
        clean_pf_title = re.sub(r"^\s*حساب\s+GitHub\s*[—–-]\s*", "", portfolio["title"]).strip()
        if include_link and raw_url and not url_is_fake:
            portfolio_line = (
                f"\nكما يمكنك معاينة نموذج عمل قريب من فكرتك ({clean_pf_title}): {raw_url}"
            )
        else:
            portfolio_line = (
                f"\nسبق لي تنفيذ أعمال قريبة من ذلك ({clean_pf_title})، ويسعدني مشاركة نماذج منها معك مباشرة عبر الرسائل."
            )

    opening = copy_pack["opening"].format(subject=f"«{subject}»")
    text = (
        f"{opening}\n\n"
        f"{copy_pack['plan']}"
        f"{portfolio_line}\n\n"
        f"ألتزم بالتسليم خلال {days_ar} مع تواصل مستمر حتى تستلم العمل جاهزاً ومطابقاً لما تريد. "
        f"{copy_pack['question']}"
    )

    if len(text) < min_chars:
        text += (
            "\n\nأحرص دائماً على وضوح الخطوات وجودة الكود والالتزام التام بالموعد المتفق عليه."
        )

    notes_parts = ["تم التوليد بالوضع الذكي المحلي (أضف مفتاح Gemini API في الإعدادات لتخصيص أعمق بالذكاء الاصطناعي)."]
    if url_is_fake:
        notes_parts.append("تم تجاهل رابط نموذج العمل لأنه لا يزال تجريبياً؛ استبدله برابطك الحقيقي من تبويب الإعدادات.")
    elif platform == "mostaql" and include_link and raw_url:
        notes_parts.append("تنبيه مستقل: قد تمنع المنصة الروابط الخارجية في نص العرض؛ راجع الرابط قبل الإرسال.")

    return {
        "proposal_text": text.strip(),
        "price": price,
        "duration_days": days,
        "portfolio_title": portfolio.get("title", ""),
        "portfolio_link": "" if url_is_fake else raw_url,
        "ai_notes": " | ".join(notes_parts),
        "used_ai": False,
    }


def generate_proposal(
    project: dict[str, Any],
    profile: dict[str, Any] | None = None,
    *,
    include_portfolio_link: bool | None = None,
) -> dict[str, Any]:
    """
    توليد عرض مخصص وطبيعي للمشروع المحدد مع اقتراح السعر والمدة ونموذج العمل الأنسب.
    """
    prof = profile or load_profile()
    prefs = prof.get("proposal_preferences", {})
    include_link = (
        include_portfolio_link
        if include_portfolio_link is not None
        else bool(prefs.get("include_portfolio_link_in_text", True))
    )
    portfolio = select_best_portfolio(project, prof)
    est_price, est_days = _estimate_price_and_days(project, prof)

    settings = load_runtime_settings()
    api_key = settings["gemini_api_key"].strip()
    model = settings["gemini_model"].strip()
    platform = project.get("platform", "")
    min_chars = int(PLATFORMS.get(platform, {}).get("min_proposal_chars", 150))

    client = _get_gemini_client(api_key)
    if client is None:
        return _fallback_proposal(project, prof, portfolio, est_price, est_days, include_link)

    description = (project.get("full_description") or project.get("brief") or "").strip()
    # تصفية الروابط التجريبية قبل إرسالها إلى Gemini حتى لا تظهر أبداً في أي عرض
    real_portfolio_links = [
        item for item in (prof.get("portfolio_links") or []) if not is_placeholder_url(item.get("url", ""))
    ]
    has_real_links = len(real_portfolio_links) > 0
    portfolio_list_json = json.dumps(real_portfolio_links or prof.get("portfolio_links", []), ensure_ascii=False)

    if include_link and has_real_links:
        link_instruction = "اذكر نموذج العمل الأنسب مع رابطه الحقيقي بشكل طبيعي داخل العرض."
    else:
        link_instruction = "اذكر خبرتك أو نموذج عمل مشابه بالوصف فقط بدون وضع أي رابط خارجي أو رابط تجريبي."

    mostaql_hint = (
        "ملاحظة مهمة لمنصة مستقل: يجب ألا يقل نص العرض عن 230 حرفاً، وتجنّب الروابط الخارجية غير المسموحة."
        if platform == "mostaql"
        else f"تأكد أن لا يقل طول العرض عن {min_chars} حرفاً."
    )

    subject = clean_project_subject(project.get("title", ""))
    days_ar = format_arabic_days(est_days)

    prompt = f"""أنت مستقل عربي عملي وودود (مستوى مبتدئ إلى متوسط) تكتب عرضاً حقيقياً ومقنعاً لمشروع عمل حر.

معلومات المستقل:
- الوصف: {prof.get('summary', '')}
- النبرة المطلوبة: {prefs.get('tone', 'ودود وعملي وطبيعي')}
- قائمة نماذج الأعمال: {portfolio_list_json}
- السعر المقترح مبدئياً: {est_price}$ | المدة المبدئية: {days_ar}

تفاصيل المشروع:
- المنصة: {PLATFORMS.get(platform, {}).get('name_ar', platform)}
- موضوع المشروع: {subject}
- العنوان الأصلي: {project.get('title', '')}
- التفاصيل الكاملة: {description[:2500]}
- الميزانية المعلنة: {project.get('budget_text') or 'غير محددة'}
- المدة المعلنة: {project.get('duration_text') or 'غير محددة'}
- المهارات: {', '.join(project.get('skills') or []) or 'غير محددة'}

شروط صارمة لجودة العرض:
1. اكتب عرضاً بشرياً دافئاً وطبيعياً ومخصصاً لهذا المشروع بالذات (اذكر تفصيلة أو تفصيلتين فعليتين من طلب العميل بصياغتك الخاصة دون نسخ حرفي).
2. ممنوع استخدام عبارات مستهلكة مثل «يسعدني ويشرفني» أو «خبرة 10 سنوات»، وممنوع كتابة «مشروعك مطلوب مبرمج...».
3. ممنوع إدراج أي رابط تجريبي مثل example.com أو your-username.
4. التزم بسلامة اللغة العربية خصوصاً في عدد الأيام («يوم واحد»، «يومين»، «5 أيام»، «12 يوماً»).
5. اقترح خطة عمل عملية من 2-3 نقاط مختصرة، ثم اختم بسؤال تقني ذكي واحد يفتح باب المحادثة.
6. {link_instruction}
7. {mostaql_hint}
8. اقترح سعراً واقعياً بالدولار (رقم صحيح يناسب الميزانية المعلنة) ومدة تنفيذ واقعية بالأيام (رقم صحيح).

أرجع JSON صالحاً فقط بهذا الشكل:
{{
  "proposal_text": "<نص العرض الكامل بالعربية>",
  "price": <رقم صحيح بالدولار>,
  "duration_days": <رقم صحيح للأيام>,
  "portfolio_title": "<عنوان نموذج العمل المختار>",
  "portfolio_link": "<رابط حقيقي فقط أو نص فارغ إن لم يوجد رابط حقيقي>",
  "ai_notes": "<ملاحظة قصيرة جداً للمستقل حول التسعير أو سبب اختيار النموذج>"
}}
"""
    try:
        resp = client.models.generate_content(model=model, contents=prompt)
        parsed = _extract_json_block(resp.text or "")
        text = str(parsed.get("proposal_text", "")).strip()
        # حراسة إضافية تمنع تسرب أي رابط تجريبي حتى من رد النموذج
        text = re.sub(r"https?://(?:example\.com|[^\s]*your-username)[^\s]*", "", text).strip()
        if len(text) < min_chars:
            text += (
                "\n\nسأشاركك تحديثات مستمرة خلال التنفيذ للتأكد من مطابقة العمل لكل متطلباتك بدقة."
            )
        price = int(round(float(parsed.get("price", est_price))))
        days = int(round(float(parsed.get("duration_days", est_days))))
        raw_link = str(parsed.get("portfolio_link", "")).strip() or portfolio.get("url", "")
        p_link = "" if is_placeholder_url(raw_link) else raw_link
        p_title = str(parsed.get("portfolio_title", "")).strip() or portfolio.get("title", "")
        notes = str(parsed.get("ai_notes", "")).strip()
        if not p_link and is_placeholder_url(portfolio.get("url", "")):
            extra = "حدّث روابط نماذج أعمالك الحقيقية في تبويب الإعدادات لإرفاقها تلقائياً."
            notes = f"{notes} | {extra}" if notes else extra
        if platform == "mostaql" and "http" in text:
            extra = "تنبيه مستقل: قد ترفض المنصة الروابط الخارجية في نص العرض؛ راجع الرابط قبل الإرسال."
            notes = f"{notes} | {extra}" if notes else extra

        return {
            "proposal_text": text,
            "price": max(10, price),
            "duration_days": max(1, min(days, 365)),
            "portfolio_title": p_title,
            "portfolio_link": p_link,
            "ai_notes": notes,
            "used_ai": True,
        }
    except Exception:
        return _fallback_proposal(project, prof, portfolio, est_price, est_days, include_link)
