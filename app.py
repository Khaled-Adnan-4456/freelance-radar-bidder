"""
تطبيق "الراصد والمُقدِّم الذكي" (Freelance Radar & Smart Bidder)
واجهة Streamlit عربية كاملة (RTL) للرصد والتقييم والتقديم الذكي الآمن على المشاريع المحددة فقط.

التشغيل:
    streamlit run app.py
"""

from __future__ import annotations

import html
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from ai_engine import evaluate_project, generate_proposal, test_gemini_connection
from config import (
    PLATFORMS,
    load_profile,
    load_runtime_settings,
    save_profile,
    save_runtime_settings,
)
from database import Database
from notifier import send_test_message
from scrapers.manager import enrich_single_project, run_radar_scan
from submitters.base import BidTask, BiddingSessionControl
from submitters.runner import open_manual_login_session, start_bidding_batch

# =============================================================================
# إعداد الصفحة والتنسيق العربي الكامل (RTL + Mobile Responsive)
# =============================================================================
_ICON_PATH = Path(__file__).resolve().parent / "static" / "icons" / "icon-192.png"
st.set_page_config(
    page_title="الراصد والمُقدِّم الذكي | Freelance Radar & Smart Bidder",
    page_icon=str(_ICON_PATH) if _ICON_PATH.exists() else "🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

RTL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;800&display=swap');

html, body, [class*="css"], .stApp {
    font-family: 'Cairo', 'Segoe UI', Tahoma, sans-serif !important;
    direction: rtl;
    text-align: right;
}

/* ضبط الشريط الجانبي والمحتوى الرئيسي للغة العربية */
section[data-testid="stSidebar"] {
    direction: rtl;
    text-align: right;
}
.block-container {
    padding-top: 1.25rem;
    padding-bottom: 4.5rem;
    max-width: 1280px;
}

/* التبويبات والنماذج (مع تمرير أفقي سلس على الجوال) */
.stTabs [data-baseweb="tab-list"] {
    direction: rtl;
    gap: 0.45rem;
    border-bottom: 1px solid rgba(148, 163, 184, 0.25);
    overflow-x: auto;
    flex-wrap: nowrap;
    scrollbar-width: thin;
}
.stTabs [data-baseweb="tab"] {
    font-weight: 700;
    font-size: 0.96rem;
    padding: 0.6rem 1.1rem;
    border-radius: 10px 10px 0 0;
    white-space: nowrap;
}
input, textarea, select, [data-baseweb="select"] {
    direction: rtl;
    text-align: right;
}
/* الحقول التقنية (كلمات المرور / مفاتيح API / الروابط) من اليسار لليمين */
input[type="password"],
input[placeholder^="https://"],
.ltr-input input {
    direction: ltr !important;
    text-align: left !important;
}
[data-testid="stCheckbox"] label {
    gap: 0.45rem;
}

/* بطاقة العنوان الرئيسية */
.hero-banner {
    background: linear-gradient(135deg, #0f172a 0%, #115e59 55%, #0f766e 100%);
    color: #f8fafc;
    padding: 1.35rem 1.65rem;
    border-radius: 16px;
    margin-bottom: 1.15rem;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.14);
}
.hero-banner h1 {
    margin: 0 0 0.3rem 0;
    font-size: 1.6rem;
    font-weight: 800;
    color: #ffffff;
    line-height: 1.35;
}
.hero-banner p {
    margin: 0;
    font-size: 0.94rem;
    color: #ccfbf1;
    line-height: 1.65;
}

/* بطاقات الفرص */
.project-card {
    background: rgba(255, 255, 255, 0.03);
    border: 1px solid rgba(148, 163, 184, 0.28);
    border-radius: 14px;
    padding: 1rem 1.15rem;
    margin-bottom: 0.85rem;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
    word-wrap: break-word;
    overflow-wrap: anywhere;
}
.project-card:hover {
    border-color: #0d9488;
    box-shadow: 0 4px 16px rgba(13, 148, 136, 0.10);
}
.card-title-link {
    font-size: 1.07rem;
    font-weight: 800;
    color: inherit;
    text-decoration: none;
    line-height: 1.5;
}
.card-title-link:hover {
    color: #0d9488;
    text-decoration: underline;
}

/* الشارات (Badges) */
.badge-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    align-items: center;
    margin: 0.45rem 0 0.55rem 0;
}
.pill {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    padding: 0.18rem 0.65rem;
    border-radius: 999px;
    font-size: 0.8rem;
    font-weight: 700;
    line-height: 1.45;
}
.pill-score-high { background: #dcfce7; color: #166534; border: 1px solid #86efac; }
.pill-score-mid  { background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; }
.pill-score-low  { background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }
.pill-platform   { background: #e0f2fe; color: #075985; border: 1px solid #7dd3fc; }
.pill-meta       { background: rgba(148, 163, 184, 0.14); color: inherit; border: 1px solid rgba(148, 163, 184, 0.25); }
.pill-submitted  { background: #ede9fe; color: #5b21b6; border: 1px solid #c4b5fd; }
.pill-warn       { background: #fee2e2; color: #991b1b; border: 1px solid #fca5a5; }

.reason-box {
    background: rgba(13, 148, 136, 0.08);
    border-right: 3px solid #0d9488;
    padding: 0.45rem 0.75rem;
    border-radius: 8px;
    font-size: 0.88rem;
    margin-top: 0.35rem;
    line-height: 1.6;
}

/* سجل التقديم المباشر */
.live-log-box {
    background: #0f172a;
    color: #e2e8f0;
    border-radius: 12px;
    padding: 0.9rem 1rem;
    max-height: 320px;
    overflow-y: auto;
    font-family: 'Consolas', 'Cairo', monospace;
    font-size: 0.84rem;
    line-height: 1.75;
    direction: rtl;
}
.log-info    { color: #cbd5e1; }
.log-success { color: #4ade80; font-weight: 600; }
.log-warning { color: #fbbf24; font-weight: 600; }
.log-error   { color: #f87171; font-weight: 700; }

/* تجاوب كامل مع الجوال والأجهزة اللوحية */
@media (max-width: 768px) {
    .block-container {
        padding-top: 0.8rem;
        padding-left: 0.75rem;
        padding-right: 0.75rem;
        padding-bottom: 5.5rem;
    }
    .hero-banner {
        padding: 1rem 1.05rem;
        border-radius: 12px;
    }
    .hero-banner h1 {
        font-size: 1.22rem;
    }
    .hero-banner p {
        font-size: 0.84rem;
    }
    .project-card {
        padding: 0.85rem 0.9rem;
    }
    .card-title-link {
        font-size: 0.98rem;
    }
    .pill {
        font-size: 0.74rem;
        padding: 0.14rem 0.52rem;
    }
    .stTabs [data-baseweb="tab"] {
        font-size: 0.88rem;
        padding: 0.5rem 0.8rem;
    }
}
</style>
"""
st.markdown(RTL_CSS, unsafe_allow_html=True)


# =============================================================================
# موارد وحالة الجلسة (Session State)
# =============================================================================
@st.cache_resource
def get_database() -> Database:
    return Database()


@st.cache_resource
def get_bid_control() -> BiddingSessionControl:
    """كائن تحكم مشترك وآمن لجلسة Playwright الخلفية."""
    return BiddingSessionControl()


db = get_database()
bid_control = get_bid_control()

if "selected_urls" not in st.session_state:
    st.session_state["selected_urls"] = []
if "last_scan_time" not in st.session_state:
    st.session_state["last_scan_time"] = None
if "last_scan_summary" not in st.session_state:
    st.session_state["last_scan_summary"] = None
if "auto_refresh_enabled" not in st.session_state:
    st.session_state["auto_refresh_enabled"] = False
if "pending_draft_updates" not in st.session_state:
    st.session_state["pending_draft_updates"] = {}


def has_placeholder_portfolio_links(prof: dict[str, Any]) -> bool:
    """التحقق مما إذا كانت روابط نماذج الأعمال ما زالت تحتوي روابط تجريبية."""
    for item in prof.get("portfolio_links") or []:
        u = str(item.get("url") or "").lower()
        if "example.com" in u or "your-username" in u:
            return True
    return False


DOMAIN_LABELS: dict[str, str] = {
    "web_python": "تطوير الويب وبايثون",
    "ai_data": "الذكاء الاصطناعي والبيانات",
    "ui_tech_content": "واجهات ومحتوى تقني",
    "voiceover": "التعليق الصوتي",
    "other": "مجالات أخرى",
}

STATUS_LABELS_AR: dict[str, str] = {
    "filled": "تم التعبئة للمراجعة",
    "submitted": "تم الإرسال تلقائياً",
    "failed": "فشل",
    "skipped_duplicate": "تم التجاوز (مكرر)",
}

MODE_LABELS_AR: dict[str, str] = {
    "fill_only": "تعبئة فقط (آمن)",
    "auto_submit": "إرسال تلقائي",
}


def is_within_hours(published_at_utc: str, hours: float) -> bool:
    if not published_at_utc:
        return False
    try:
        dt = datetime.fromisoformat(published_at_utc.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_h = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
        return age_h <= hours
    except ValueError:
        return False


def trigger_radar_scan(platform_keys: list[str], show_status_box: bool = True) -> None:
    if not platform_keys:
        st.warning("اختر منصة واحدة على الأقل للرصد.")
        return

    if show_status_box:
        with st.status("جاري رصد أحدث فرص العمل الحر وتقييمها...", expanded=True) as status:
            summary = run_radar_scan(
                db,
                platforms=platform_keys,
                progress_callback=lambda m: st.write(f"• {m}"),
            )
            st.session_state["last_scan_time"] = datetime.now()
            st.session_state["last_scan_summary"] = summary
            status.update(
                label=(
                    f"اكتمل الرصد — {summary['total_fetched']} مشروع "
                    f"({summary['new_count']} جديد | {summary['high_match_new']} فرصة >= 80%)"
                ),
                state="complete",
                expanded=False,
            )
    else:
        summary = run_radar_scan(db, platforms=platform_keys)
        st.session_state["last_scan_time"] = datetime.now()
        st.session_state["last_scan_summary"] = summary


def toggle_project_selection(url: str, checked: bool) -> None:
    selected: list[str] = st.session_state["selected_urls"]
    if checked and url not in selected:
        selected.append(url)
    elif not checked and url in selected:
        selected.remove(url)


def render_live_log_panel() -> None:
    """عرض السجل المباشر وأزرار التحكم بجلسة Playwright."""
    snap = bid_control.snapshot()

    if snap["running"] and snap["total_tasks"] > 0:
        pct = min(1.0, snap["current_index"] / max(1, snap["total_tasks"]))
        st.progress(
            pct,
            text=f"المشروع {snap['current_index']} من {snap['total_tasks']}: {snap['current_project_title']}",
        )

    # تنبيه الإيقاف المؤقت عند CAPTCHA أو تسجيل الدخول
    if snap["paused_for_manual"]:
        st.warning(f"⏸️ **تدخل يدوي مطلوب:** {snap['pause_reason']}")
        c1, c2 = st.columns([2, 1])
        with c1:
            if st.button("▶️ متابعة التقديم بعد الحل اليدوي", type="primary", width="stretch"):
                bid_control.resume_after_manual()
                st.rerun()
        with c2:
            if st.button("⛔ إيقاف الجلسة", width="stretch"):
                bid_control.request_stop()
                st.rerun()

    # تنبيه إبقاء المتصفح مفتوحاً في وضع Fill-Only أو تسجيل الدخول اليدوي
    elif snap["waiting_for_review_close"]:
        st.success(
            "👀 **المتصفح مفتوح للمراجعة اليدوية:** راجع العروض داخل نافذة المتصفح واضغط إرسال بنفسك، "
            "ثم اضغط الزر أدناه لإغلاق المتصفح وحفظ الجلسة."
        )
        if st.button("✅ إنهاء وإغلاق المتصفح", type="primary", width="stretch"):
            bid_control.request_close_browser()
            time.sleep(0.5)
            st.rerun()

    elif snap["running"]:
        if st.button("⛔ إيقاف جلسة التقديم", width="stretch"):
            bid_control.request_stop()
            st.rerun()

    # صندوق السجل المباشر
    if snap["logs"]:
        st.markdown("**📡 السجل المباشر للتقديم (Live Log):**")
        lines_html = []
        for entry in snap["logs"][-80:]:
            lvl = entry.get("level", "info")
            css_cls = f"log-{lvl}" if lvl in {"info", "success", "warning", "error"} else "log-info"
            msg = html.escape(entry.get("message", ""))
            ts = html.escape(entry.get("time", ""))
            lines_html.append(f'<div class="{css_cls}">[{ts}] {msg}</div>')
        st.markdown(f'<div class="live-log-box">{"".join(lines_html)}</div>', unsafe_allow_html=True)


# استخدام st.fragment للتحديث الحي بدون إعادة تحميل الصفحة بالكامل
if hasattr(st, "fragment"):
    @st.fragment(run_every=timedelta(seconds=2))
    def live_bidding_monitor_fragment() -> None:
        snap = bid_control.snapshot()
        if snap["running"] or snap["logs"]:
            render_live_log_panel()

    @st.fragment(run_every=timedelta(minutes=15))
    def auto_refresh_radar_fragment(active_platforms: list[str]) -> None:
        if not st.session_state.get("auto_refresh_enabled"):
            return
        last = st.session_state.get("last_scan_time")
        now = datetime.now()
        if last is None or (now - last) >= timedelta(minutes=14):
            trigger_radar_scan(active_platforms, show_status_box=False)
            st.toast("🔄 تم تحديث فرص العمل الحر تلقائياً (دورة 15 دقيقة).")
else:
    def live_bidding_monitor_fragment() -> None:
        snap = bid_control.snapshot()
        if snap["running"] or snap["logs"]:
            render_live_log_panel()
            if snap["running"]:
                if st.button("🔄 تحديث السجل المباشر"):
                    st.rerun()

    def auto_refresh_radar_fragment(active_platforms: list[str]) -> None:
        pass


# =============================================================================
# الشريط الجانبي: التحديث + الفلاتر + الإحصائيات
# =============================================================================
profile = load_profile()
runtime_settings = load_runtime_settings()
stats = db.get_stats()

with st.sidebar:
    st.markdown("### 🎯 الراصد والمُقدِّم الذكي")
    st.caption("جميع المنصات الـ 6 مفعّلة: مستقل، نفذلي، كفيل، خمسات، بحر، أريد")

    all_platform_keys = [k for k, v in PLATFORMS.items() if v.get("enabled")]
    fast_http_keys = [
        k for k in all_platform_keys if not PLATFORMS[k].get("uses_playwright_scrape")
    ]
    scan_platforms = st.multiselect(
        "المنصات المراد رصدها الآن",
        options=all_platform_keys,
        default=fast_http_keys,
        format_func=lambda k: (
            f"{PLATFORMS[k]['name_ar']} (Playwright)"
            if PLATFORMS[k].get("uses_playwright_scrape")
            else PLATFORMS[k]["name_ar"]
        ),
        help="المنصات الـ 4 الأولى سريعة جداً عبر HTTP، بينما بحر وأريد تستخدمان المتصفح (Playwright).",
    )

    if st.button("🔄 تحديث الفرص الآن", type="primary", width="stretch"):
        trigger_radar_scan(scan_platforms, show_status_box=True)

    st.session_state["auto_refresh_enabled"] = st.toggle(
        f"تحديث تلقائي كل {runtime_settings.get('auto_refresh_minutes', 15)} دقيقة",
        value=st.session_state["auto_refresh_enabled"],
    )
    if st.session_state["last_scan_time"]:
        st.caption(
            f"آخر تحديث: {st.session_state['last_scan_time'].strftime('%H:%M:%S')}"
        )

    st.divider()
    st.markdown("#### 🔍 فلاتر راصد الفرص")

    filter_platforms = st.multiselect(
        "تصفية حسب المنصة",
        options=all_platform_keys,
        default=all_platform_keys,
        format_func=lambda k: PLATFORMS[k]["name_ar"],
        key="filter_platforms",
    )

    domain_options = list(DOMAIN_LABELS.keys())
    filter_domains = st.multiselect(
        "تصفية حسب المجال",
        options=domain_options,
        default=["web_python", "ai_data", "ui_tech_content"]
        + (["voiceover"] if profile.get("domains", {}).get("voiceover", {}).get("enabled") else [])
        + ["other"],
        format_func=lambda k: DOMAIN_LABELS.get(k, k),
        key="filter_domains",
    )

    priority_cfg = profile.get("opportunity_priority", {})
    filter_max_bids = st.slider(
        "أقصى عدد عروض",
        min_value=0,
        max_value=60,
        value=int(priority_cfg.get("max_bids", 15)),
        step=1,
    )
    filter_min_score = st.slider(
        "أقل نسبة تطابق (%)",
        min_value=0,
        max_value=100,
        value=30,
        step=5,
    )
    filter_recent_only = st.checkbox(
        f"الفرص الحديثة فقط (آخر {priority_cfg.get('max_age_hours', 2)} ساعة)",
        value=False,
    )
    filter_hide_submitted = st.checkbox("إخفاء المشاريع المقدَّم عليها مسبقاً", value=False)
    filter_search = st.text_input("بحث في العنوان أو الوصف", placeholder="مثال: python، متجر، yolo...")

    st.divider()
    st.markdown("#### 📊 ملخص سريع")
    m1, m2 = st.columns(2)
    m1.metric("إجمالي الفرص", stats["total_projects"])
    m2.metric("تطابق >= 80%", stats["high_match"])
    m3, m4 = st.columns(2)
    m3.metric("في السلة", len(st.session_state["selected_urls"]))
    m4.metric("تقديمات مسجلة", stats["total_submitted"] + stats["total_filled"])

    st.divider()
    with st.expander("📲 تثبيت التطبيق (PWA) والمساعدة", expanded=False):
        st.markdown(
            """
            - **اختصار سطح المكتب (Chrome / Edge / Android):** اضغط زر **«إضافة اختصار لسطح المكتب»** الظاهر أسفل يسار الشاشة لتثبيت التطبيق بضغطة زر.
            - **آيفون (Safari):** اضغط زر المشاركة `⬆️` ← **«إضافة إلى الشاشة الرئيسية»**.
            - **تشغيل PWA محلياً:** استخدم `run_app.bat` أو `py -3.13 server.py` لتفعيل `manifest.json` و`Service Worker` وصفحة `404`.
            """
        )
        st.caption(
            "💡 بحر وأريد مواقع تفاعلية (SPA)؛ عند اختيارهما في الرصد سيفتح المتصفح تلقائياً لجلبهما عبر جلسة browser_profile/."
        )

# تشغيل فحص التحديث التلقائي الصامت
if st.session_state.get("auto_refresh_enabled"):
    auto_refresh_radar_fragment(scan_platforms)


# =============================================================================
# الترويسة الرئيسية والتبويبات الأربعة
# =============================================================================
ai_mode_badge = (
    f"Gemini AI ({runtime_settings['gemini_model']})"
    if runtime_settings.get("gemini_api_key")
    else "وضع الكلمات المفتاحية الاحتياطي"
)
hero_html = (
    '<div class="hero-banner">'
    '<h1>🎯 الراصد والمُقدِّم الذكي — Freelance Radar &amp; Smart Bidder</h1>'
    '<p>'
    'رصد وتقييم ذكي لفرص العمل الحر العربية (مستقل، نفذلي، كفيل، خمسات، بحر، أريد) '
    f'• محرك التقييم: <b>{html.escape(ai_mode_badge)}</b> '
    '• التقديم يتم فقط على المشاريع التي تحددها بنفسك'
    '</p>'
    '</div>'
)
st.markdown(hero_html, unsafe_allow_html=True)

# عرض ملخص آخر دورة رصد إن وُجدت أخطاء معزولة
if st.session_state.get("last_scan_summary"):
    res_map = st.session_state["last_scan_summary"].get("platform_results", {})
    for p_key, p_info in res_map.items():
        if not p_info.get("ok") and p_info.get("error"):
            p_name = PLATFORMS.get(p_key, {}).get("name_ar", p_key)
            st.warning(f"⚠️ تنبيه في منصة **{p_name}** (لم يؤثر على بقية المنصات): {p_info['error']}")

tab_radar, tab_basket, tab_history, tab_settings = st.tabs(
    [
        "📡 راصد الفرص",
        f"🧺 سلة التقديم ({len(st.session_state['selected_urls'])})",
        "📜 سجل التقديمات",
        "⚙️ الإعدادات والملف الشخصي",
    ]
)


# =============================================================================
# التبويب 1: راصد الفرص
# =============================================================================
with tab_radar:
    projects = db.get_projects(
        platforms=filter_platforms or None,
        domains=filter_domains or None,
        max_bids=filter_max_bids,
        min_score=filter_min_score,
        search_query=filter_search,
        limit=150,
    )

    max_age_h = float(priority_cfg.get("max_age_hours", 2))
    if filter_recent_only:
        projects = [p for p in projects if is_within_hours(p.get("published_at_utc", ""), max_age_h)]
    if filter_hide_submitted:
        projects = [
            p for p in projects if p.get("latest_submission_status") not in {"submitted", "filled"}
        ]

    top_c1, top_c2, top_c3 = st.columns([3, 1.4, 1.4])
    with top_c1:
        st.markdown(f"#### الفرص المطابقة المعروضة: **{len(projects)}**")
    with top_c2:
        if st.session_state["selected_urls"]:
            if st.button("🗑️ إفراغ السلة", width="stretch"):
                st.session_state["selected_urls"] = []
                st.rerun()
    with top_c3:
        if st.button("🔄 رصد فرص جديدة", key="radar_top_refresh", width="stretch"):
            trigger_radar_scan(scan_platforms, show_status_box=True)
            st.rerun()

    if not projects:
        st.info(
            "لا توجد فرص مطابقة للفلاتر الحالية بعد. اضغط **«تحديث الفرص الآن»** في الشريط الجانبي لجلب أحدث المشاريع من المنصات المختارة، "
            "أو خفّف حد نسبة التطابق من الشريط الجانبي."
        )
    else:
        for proj in projects:
            url = proj["project_url"]
            score = int(proj.get("match_score", 0) or 0)
            score_cls = (
                "pill-score-high"
                if score >= 80
                else ("pill-score-mid" if score >= 55 else "pill-score-low")
            )
            p_name = PLATFORMS.get(proj["platform"], {}).get("name_ar", proj["platform"])
            domain_lbl = DOMAIN_LABELS.get(proj.get("domain", "other"), "أخرى")
            budget_lbl = proj.get("budget_text") or "الميزانية بصفحة المشروع"
            pub_lbl = proj.get("published_at_text") or "غير محدد"
            bids_val = int(proj.get("bids_count", 0) or 0)
            prev_status = proj.get("latest_submission_status")
            is_selected = url in st.session_state["selected_urls"]

            col_chk, col_card = st.columns([0.11, 0.89])
            with col_chk:
                st.write("")
                checked = st.checkbox(
                    "تحديد",
                    value=is_selected,
                    key=f"chk_{proj['id']}",
                    help="حدد هذا المشروع لإضافته إلى سلة التقديم",
                )
                if checked != is_selected:
                    toggle_project_selection(url, checked)
                    st.rerun()

            with col_card:
                submitted_badge = ""
                if prev_status in {"submitted", "filled"}:
                    submitted_badge = (
                        f'<span class="pill pill-submitted">✅ {STATUS_LABELS_AR.get(prev_status, prev_status)}</span>'
                    )
                complex_badge = (
                    '<span class="pill pill-warn">⚠️ قد يكون معقداً لمستواك</span>'
                    if proj.get("is_too_complex")
                    else ""
                )
                recent_badge = (
                    '<span class="pill pill-score-high">🔥 حديث جداً</span>'
                    if is_within_hours(proj.get("published_at_utc", ""), max_age_h)
                    else ""
                )

                reason_txt = html.escape(proj.get("match_reason") or "بانتظار التقييم.")
                title_esc = html.escape(proj["title"])
                url_esc = html.escape(url)

                badges_html = "".join(
                    b
                    for b in (
                        f'<span class="pill {score_cls}">🎯 تطابق {score}%</span>',
                        f'<span class="pill pill-platform">🌐 {html.escape(p_name)}</span>',
                        f'<span class="pill pill-meta">🏷 {html.escape(domain_lbl)}</span>',
                        f'<span class="pill pill-meta">💰 {html.escape(budget_lbl)}</span>',
                        f'<span class="pill pill-meta">📊 {bids_val} عروض</span>',
                        f'<span class="pill pill-meta">⏱ {html.escape(pub_lbl)}</span>',
                        recent_badge,
                        submitted_badge,
                        complex_badge,
                    )
                    if b
                )
                card_html = (
                    '<div class="project-card">'
                    f'<div><a class="card-title-link" href="{url_esc}" target="_blank" rel="noopener noreferrer">{title_esc} ↗</a></div>'
                    f'<div class="badge-row">{badges_html}</div>'
                    f'<div class="reason-box">💡 <b>التقييم:</b> {reason_txt}</div>'
                    '</div>'
                )
                st.markdown(card_html, unsafe_allow_html=True)
                brief_text = proj.get("full_description") or proj.get("brief") or ""
                if brief_text:
                    with st.expander("عرض تفاصيل المشروع المختصرة", expanded=False):
                        st.write(brief_text[:1200] + ("..." if len(brief_text) > 1200 else ""))
                        if proj.get("skills"):
                            st.caption("المهارات: " + " • ".join(proj["skills"]))


# =============================================================================
# التبويب 2: سلة التقديم (التوليد + التعديل اليدوي + التقديم الآمن)
# =============================================================================
with tab_basket:
    # تطبيق أي تحديثات معلقة لمسودات العروض قبل إنشاء عناصر الإدخال (يمنع StreamlitAPIException)
    pending_updates: dict[int, dict[str, Any]] = st.session_state.get("pending_draft_updates", {})
    if pending_updates:
        for u_pid, u_vals in list(pending_updates.items()):
            st.session_state[f"draft_price_{u_pid}"] = int(u_vals["price"])
            st.session_state[f"draft_days_{u_pid}"] = int(u_vals["duration_days"])
            st.session_state[f"draft_text_{u_pid}"] = str(u_vals["proposal_text"])
            st.session_state[f"draft_link_{u_pid}"] = str(u_vals["portfolio_link"])
        st.session_state["pending_draft_updates"] = {}

    selected_urls: list[str] = st.session_state["selected_urls"]
    selected_projects = db.get_projects_by_urls(selected_urls)

    if has_placeholder_portfolio_links(profile):
        st.warning(
            "⚠️ **تنبيه:** روابط نماذج الأعمال في `profile.json` ما زالت تحتوي روابط تجريبية (`example.com` / `your-username`). "
            "يُفضّل استبدالها بروابط أعمالك الحقيقية من تبويب **«الإعدادات والملف الشخصي ← نماذج الأعمال»** قبل التقديم."
        )

    # شريط تسجيل الدخول اليدوي لمرة واحدة
    b_top1, b_top2 = st.columns([2.2, 1.3])
    with b_top1:
        st.markdown(f"#### 🧺 المشاريع المحددة للتقديم: **{len(selected_projects)}**")
        st.caption(
            "لن يتم التقديم على أي مشروع إلا المشاريع الظاهرة في هذه السلة فقط وبعد مراجعتك."
        )
    with b_top2:
        if st.button(
            "🔐 فتح المتصفح لتسجيل الدخول اليدوي",
            width="stretch",
            disabled=bid_control.snapshot()["running"],
            help="افتح المتصفح مرة واحدة لتسجيل الدخول في المنصات المختارة وحفظ الجلسة داخل browser_profile/",
        ):
            open_manual_login_session(scan_platforms or all_platform_keys, bid_control)
            st.rerun()

    if not selected_projects:
        st.info(
            "سلة التقديم فارغة حالياً. انتقل إلى تبويب **«راصد الفرص»** وحدد المشاريع التي ترغب في التقديم عليها فقط."
        )
    else:
        gen_c1, gen_c2 = st.columns([1.8, 1.5])
        with gen_c1:
            include_link_opt = st.checkbox(
                "تضمين رابط نموذج العمل داخل نص العرض تلقائياً",
                value=bool(profile.get("proposal_preferences", {}).get("include_portfolio_link_in_text", True)),
                help="ملاحظة: منصة مستقل قد تمنع الروابط الخارجية أحياناً في نص العرض، ويمكنك تعديل النص بحرية قبل البدء.",
            )
        with gen_c2:
            if st.button("✨ توليد عروض للمشاريع المحددة", type="primary", width="stretch"):
                with st.status("جاري جلب التفاصيل الكاملة وتوليد عروض مخصصة...", expanded=True) as status:
                    for proj in selected_projects:
                        st.write(f"• تحليل وتوليد عرض لـ: **{proj['title']}**")
                        enriched = enrich_single_project(db, proj)
                        gen = generate_proposal(
                            enriched,
                            profile,
                            include_portfolio_link=include_link_opt,
                        )
                        db.save_draft(
                            project_url=proj["project_url"],
                            proposal_text=gen["proposal_text"],
                            price=gen["price"],
                            duration_days=gen["duration_days"],
                            portfolio_link=gen["portfolio_link"],
                            portfolio_title=gen["portfolio_title"],
                            ai_notes=gen["ai_notes"],
                        )
                        # تحديث قيم حقول التعديل في الواجهة
                        st.session_state[f"draft_price_{proj['id']}"] = int(gen["price"])
                        st.session_state[f"draft_days_{proj['id']}"] = int(gen["duration_days"])
                        st.session_state[f"draft_text_{proj['id']}"] = gen["proposal_text"]
                        st.session_state[f"draft_link_{proj['id']}"] = gen["portfolio_link"]
                    status.update(label="✅ تم توليد جميع العروض وجاهزة للمراجعة والتعديل!", state="complete")
                st.rerun()

        st.divider()

        ready_tasks: list[BidTask] = []
        portfolio_options = profile.get("portfolio_links", [])

        for proj in selected_projects:
            url = proj["project_url"]
            pid = proj["id"]
            p_name = PLATFORMS.get(proj["platform"], {}).get("name_ar", proj["platform"])
            draft = db.get_draft(url) or {}
            already_sub, prev_stat = db.is_already_submitted(url)

            with st.container(border=True):
                h1, h2 = st.columns([4.5, 1])
                with h1:
                    st.markdown(
                        f"**[{proj['title']}]({url})** &nbsp; • &nbsp; 🌐 `{p_name}` "
                        f"&nbsp; • &nbsp; 💰 {proj.get('budget_text') or 'غير محددة'} "
                        f"&nbsp; • &nbsp; 🎯 {proj.get('match_score', 0)}%"
                    )
                with h2:
                    if st.button("إزالة ❌", key=f"rm_{pid}", width="stretch"):
                        toggle_project_selection(url, False)
                        st.rerun()

                if already_sub:
                    st.warning(
                        f"🛡️ **حماية ضد التكرار:** سبق تسجيل تقديم لهذا الرابط ({STATUS_LABELS_AR.get(prev_stat or '', prev_stat)}). "
                        f"سيتم تجاوزه تلقائياً عند البدء."
                    )

                if draft.get("ai_notes"):
                    st.caption(f"💡 ملاحظة الذكاء الاصطناعي: {draft['ai_notes']}")

                col_p, col_d, col_pf = st.columns([1, 1, 2.2])
                with col_p:
                    price_val = st.number_input(
                        "السعر المقترح ($)",
                        min_value=5,
                        max_value=5000,
                        value=int(draft.get("price") or 50),
                        step=5,
                        key=f"draft_price_{pid}",
                    )
                with col_d:
                    days_val = st.number_input(
                        "مدة التنفيذ (أيام)",
                        min_value=1,
                        max_value=365,
                        value=int(draft.get("duration_days") or 5),
                        step=1,
                        key=f"draft_days_{pid}",
                    )
                with col_pf:
                    link_val = st.text_input(
                        "نموذج العمل المختار",
                        value=str(draft.get("portfolio_link") or ""),
                        key=f"draft_link_{pid}",
                        help="الرابط الأنسب الذي اقترحه النظام من ملف profile.json",
                    )
                    if portfolio_options:
                        titles_str = " | ".join(item.get("title", "") for item in portfolio_options[:3])
                        st.caption(f"النموذج: {draft.get('portfolio_title') or titles_str}")

                text_val = st.text_area(
                    "نص العرض (قابل للتعديل اليدوي قبل التقديم)",
                    value=str(draft.get("proposal_text") or ""),
                    height=180,
                    key=f"draft_text_{pid}",
                    placeholder="اضغط «توليد عروض للمشاريع المحددة» أو اكتب عرضك هنا...",
                )

                min_chars = int(PLATFORMS.get(proj["platform"], {}).get("min_proposal_chars", 80))
                char_count = len(text_val.strip())
                fc1, fc2, fc3 = st.columns([2, 1, 1])
                with fc1:
                    if char_count == 0:
                        st.caption("⚠️ لم يتم توليد أو كتابة عرض بعد.")
                    elif char_count < min_chars:
                        st.caption(f"⚠️ عدد الأحرف: {char_count} (الحد الأدنى الموصى به في {p_name}: {min_chars} حرفاً)")
                    else:
                        st.caption(f"✅ عدد الأحرف: {char_count} حرفاً")
                with fc2:
                    if st.button("💾 حفظ التعديل", key=f"save_draft_{pid}", width="stretch"):
                        db.save_draft(
                            project_url=url,
                            proposal_text=text_val,
                            price=price_val,
                            duration_days=days_val,
                            portfolio_link=link_val,
                            portfolio_title=draft.get("portfolio_title", ""),
                            ai_notes=draft.get("ai_notes", ""),
                        )
                        st.toast("تم حفظ مسودة العرض.")
                with fc3:
                    if st.button("🔄 إعادة التوليد", key=f"regen_{pid}", width="stretch"):
                        enriched = enrich_single_project(db, proj)
                        gen = generate_proposal(
                            enriched,
                            profile,
                            include_portfolio_link=include_link_opt,
                        )
                        db.save_draft(
                            project_url=url,
                            proposal_text=gen["proposal_text"],
                            price=gen["price"],
                            duration_days=gen["duration_days"],
                            portfolio_link=gen["portfolio_link"],
                            portfolio_title=gen["portfolio_title"],
                            ai_notes=gen["ai_notes"],
                        )
                        # جدولة تحديث الحقول في الدورة القادمة قبل إنشاء العناصر (آمن تماماً في Streamlit)
                        st.session_state["pending_draft_updates"][pid] = {
                            "price": int(gen["price"]),
                            "duration_days": int(gen["duration_days"]),
                            "proposal_text": gen["proposal_text"],
                            "portfolio_link": gen["portfolio_link"],
                        }
                        st.rerun()

                if text_val.strip() and not already_sub:
                    ready_tasks.append(
                        BidTask(
                            project_url=url,
                            project_title=proj["title"],
                            platform=proj["platform"],
                            proposal_text=text_val.strip(),
                            price=float(price_val),
                            duration_days=int(days_val),
                            portfolio_link=link_val.strip(),
                            mode="fill_only",
                        )
                    )

        # لوحة اختيار وضع التشغيل وبدء التقديم
        st.divider()
        st.markdown("#### 🛡️ إعدادات الأمان وبدء التقديم")

        mode_choice = st.radio(
            "اختر وضع التشغيل:",
            options=["fill_only", "auto_submit"],
            index=0,
            format_func=lambda m: (
                "🛡️ الوضع الآمن — التعبئة للمراجعة فقط (Fill-Only، الافتراضي): يملأ الحقول ويترك لك ضغط زر الإرسال"
                if m == "fill_only"
                else "🚀 وضع الإرسال التلقائي (Auto-Submit): يملأ الحقول ويضغط زر الإرسال تلقائياً بعد موافقتك"
            ),
        )

        auto_confirmed = True
        if mode_choice == "auto_submit":
            st.warning(
                "⚠️ في وضع **الإرسال التلقائي** سيتم إرسال العروض مباشرة بمجرد تعبئتها. تأكد من مراجعة السعر والمدة والنص لكل مشروع أعلاه."
            )
            auto_confirmed = st.checkbox(
                "أؤكد أنني راجعت جميع العروض أعلاه وأوافق على إرسالها تلقائياً.",
                value=False,
            )

        st.caption(
            f"قواعد الأمان المفعّلة تلقائياً: متصفح مرئي (headless=False) • جلسة محفوظة في browser_profile/ • "
            f"كتابة بشرية وتأخير 2–5 ثوانٍ بين الحقول • فاصل عشوائي {runtime_settings.get('project_delay_min', 30)}–{runtime_settings.get('project_delay_max', 90)} ثانية بين المشاريع • "
            f"إيقاف مؤقت عند CAPTCHA/Login • منع التقديم المزدوج عبر SQLite."
        )

        can_start = (
            len(ready_tasks) > 0
            and auto_confirmed
            and not bid_control.snapshot()["running"]
        )
        if st.button(
            f"▶️ ابدأ التقديم على ({len(ready_tasks)}) مشروع جاهز",
            type="primary",
            width="stretch",
            disabled=not can_start,
        ):
            for t in ready_tasks:
                t.mode = mode_choice
                db.save_draft(
                    project_url=t.project_url,
                    proposal_text=t.proposal_text,
                    price=t.price,
                    duration_days=t.duration_days,
                    portfolio_link=t.portfolio_link,
                )
            start_bidding_batch(ready_tasks, bid_control, db)
            st.rerun()

    st.divider()
    live_bidding_monitor_fragment()


# =============================================================================
# التبويب 3: سجل التقديمات (SQLite)
# =============================================================================
with tab_history:
    st.markdown("#### 📜 سجل التقديمات المحفوظ في قاعدة البيانات (SQLite)")

    hc1, hc2, hc3 = st.columns([1.2, 1.2, 2.5])
    with hc1:
        hist_platform = st.selectbox(
            "المنصة",
            options=["all", *all_platform_keys],
            format_func=lambda k: "الكل" if k == "all" else PLATFORMS[k]["name_ar"],
        )
    with hc2:
        hist_status = st.selectbox(
            "الحالة",
            options=["all", "filled", "submitted", "failed"],
            format_func=lambda s: "الكل" if s == "all" else STATUS_LABELS_AR.get(s, s),
        )

    submissions = db.get_submissions(platform=hist_platform, status=hist_status, limit=300)

    k1, k2, k3 = st.columns(3)
    k1.metric("تم التعبئة للمراجعة", stats["total_filled"])
    k2.metric("تم الإرسال تلقائياً", stats["total_submitted"])
    k3.metric("محاولات فاشلة", stats["total_failed"])

    if not submissions:
        st.info("لا توجد تقديمات مسجلة في السجل بعد.")
    else:
        table_rows = []
        for s in submissions:
            table_rows.append(
                {
                    "التاريخ": s["created_at"].replace("T", " ")[:19],
                    "المنصة": PLATFORMS.get(s["platform"], {}).get("name_ar", s["platform"]),
                    "المشروع": s["project_title"],
                    "السعر ($)": s["price"],
                    "المدة (أيام)": s["duration_days"],
                    "الوضع": MODE_LABELS_AR.get(s["mode"], s["mode"]),
                    "الحالة": STATUS_LABELS_AR.get(s["status"], s["status"]),
                    "السبب / الملاحظة": s.get("error_reason") or "—",
                    "الرابط": s["project_url"],
                }
            )
        df_hist = pd.DataFrame(table_rows)
        st.dataframe(
            df_hist,
            width="stretch",
            hide_index=True,
            column_config={
                "الرابط": st.column_config.LinkColumn("رابط المشروع", display_text="فتح ↗"),
            },
        )

        csv_bytes = df_hist.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "⬇️ تصدير السجل كملف CSV",
            data=csv_bytes,
            file_name="submissions_history.csv",
            mime="text/csv",
        )

        with st.expander("معاينة نص العرض لتقديم سابق", expanded=False):
            chosen_idx = st.selectbox(
                "اختر التقديم",
                options=list(range(len(submissions))),
                format_func=lambda i: (
                    f"#{submissions[i]['id']} — {submissions[i]['project_title']} "
                    f"({STATUS_LABELS_AR.get(submissions[i]['status'], submissions[i]['status'])})"
                ),
            )
            chosen_sub = submissions[chosen_idx]
            st.markdown(f"**الرابط:** {chosen_sub['project_url']}")
            st.text_area("نص العرض المسجّل", value=chosen_sub["proposal_text"], height=160, disabled=True)


# =============================================================================
# التبويب 4: الإعدادات والملف الشخصي (profile.json + API Keys + Telegram)
# =============================================================================
with tab_settings:
    st.markdown("#### ⚙️ إدارة الملف الشخصي (`profile.json`) ومفاتيح API")

    set_tab1, set_tab2, set_tab3 = st.tabs(
        ["👤 الملف الشخصي والمهارات", "💼 نماذج الأعمال (Portfolio)", "🔑 مفاتيح API وتيليجرام والأمان"]
    )

    # --- 4.1 الملف الشخصي والمهارات ---
    with set_tab1:
        with st.form("profile_form"):
            p_name_in = st.text_input("الاسم / المسمى التعريفي", value=profile.get("name", ""))
            p_level_in = st.text_input("المستوى", value=profile.get("level", "مبتدئ إلى متوسط"))
            p_summary_in = st.text_area("النبذة التعريفية ونطاق المشاريع", value=profile.get("summary", ""), height=95)

            st.markdown("##### المجالات والمهارات (يمكنك تفعيل/إيقاف أي مسار مثل التعليق الصوتي)")
            updated_domains = {}
            for d_key, d_meta in profile.get("domains", {}).items():
                col_en, col_sk = st.columns([1, 2.5])
                with col_en:
                    en_val = st.checkbox(
                        d_meta.get("label", d_key),
                        value=bool(d_meta.get("enabled", True)),
                        key=f"dom_en_{d_key}",
                    )
                with col_sk:
                    skills_txt = st.text_area(
                        f"مهارات {d_meta.get('label', d_key)} (سطر لكل مهارة)",
                        value="\n".join(d_meta.get("skills", [])),
                        height=95,
                        key=f"dom_sk_{d_key}",
                    )
                updated_domains[d_key] = {
                    "label": d_meta.get("label", d_key),
                    "enabled": en_val,
                    "skills": [s.strip() for s in skills_txt.splitlines() if s.strip()],
                }

            st.markdown("##### أولوية الفرص وتفضيلات التسعير")
            pr1, pr2, pr3, pr4 = st.columns(4)
            with pr1:
                age_h_in = st.number_input(
                    "حداثة النشر (ساعات)",
                    min_value=1,
                    max_value=72,
                    value=int(profile.get("opportunity_priority", {}).get("max_age_hours", 2)),
                )
            with pr2:
                max_b_in = st.number_input(
                    "الحد المفضل للعروض",
                    min_value=1,
                    max_value=100,
                    value=int(profile.get("opportunity_priority", {}).get("max_bids", 15)),
                )
            with pr3:
                min_usd_in = st.number_input(
                    "أقل سعر عرض ($)",
                    min_value=5,
                    max_value=1000,
                    value=int(profile.get("proposal_preferences", {}).get("min_bid_usd", 25)),
                )
            with pr4:
                max_usd_in = st.number_input(
                    "أعلى سعر عرض مفضل ($)",
                    min_value=25,
                    max_value=5000,
                    value=int(profile.get("proposal_preferences", {}).get("max_bid_usd", 450)),
                )

            if st.form_submit_button("💾 حفظ الملف الشخصي (profile.json)", type="primary"):
                profile["name"] = p_name_in.strip()
                profile["level"] = p_level_in.strip()
                profile["summary"] = p_summary_in.strip()
                profile["domains"] = updated_domains
                profile.setdefault("opportunity_priority", {})["max_age_hours"] = int(age_h_in)
                profile["opportunity_priority"]["max_bids"] = int(max_b_in)
                profile.setdefault("proposal_preferences", {})["min_bid_usd"] = int(min_usd_in)
                profile["proposal_preferences"]["max_bid_usd"] = int(max_usd_in)
                save_profile(profile)
                st.success("✅ تم حفظ التعديلات على profile.json بنجاح.")
                st.rerun()

        if st.button("🔁 إعادة تقييم المشاريع الحالية وفق المهارات المحدّثة"):
            all_cur = db.get_projects(min_score=0, limit=2000)
            fresh_prof = load_profile()
            with st.spinner("جاري إعادة تقييم المشاريع المحفوظة..."):
                for item in all_cur:
                    ev = evaluate_project(item, fresh_prof)
                    db.update_project_evaluation(
                        item["project_url"],
                        domain=ev["domain"],
                        keyword_score=ev["keyword_score"],
                        match_score=ev["match_score"],
                        match_reason=ev["match_reason"],
                        is_too_complex=ev["is_too_complex"],
                    )
            st.success(f"تمت إعادة تقييم {len(all_cur)} مشروعاً.")
            st.rerun()

    # --- 4.2 نماذج الأعمال ---
    with set_tab2:
        st.caption("يختار محرك الذكاء الاصطناعي تلقائياً الرابط الأنسب من هذه القائمة عند توليد عرض لكل مشروع.")
        links = profile.get("portfolio_links", [])
        for idx, item in enumerate(links):
            with st.container(border=True):
                c_info, c_del = st.columns([4.5, 1])
                with c_info:
                    st.markdown(f"**{item.get('title', '')}** — `{DOMAIN_LABELS.get(item.get('domain', ''), item.get('domain', ''))}`")
                    st.markdown(f"🔗 {item.get('url', '')}")
                    st.caption(item.get("description", ""))
                    if item.get("tags"):
                        st.caption("الوسوم: " + "، ".join(item["tags"]))
                with c_del:
                    if st.button("حذف 🗑️", key=f"del_pf_{idx}", width="stretch"):
                        links.pop(idx)
                        profile["portfolio_links"] = links
                        save_profile(profile)
                        st.rerun()

        st.markdown("##### ➕ إضافة نموذج عمل جديد")
        with st.form("add_portfolio_form"):
            pf_title = st.text_input("عنوان العمل", placeholder="مثال: متجر عطور بسلة وطلب عبر واتساب")
            pf_domain = st.selectbox(
                "المجال",
                options=["web_python", "ai_data", "ui_tech_content", "voiceover"],
                format_func=lambda k: DOMAIN_LABELS.get(k, k),
            )
            pf_url = st.text_input("رابط العمل (Live / GitHub / Figma / SoundCloud)", placeholder="https://...")
            pf_desc = st.text_area("وصف مختصر للعمل", height=70)
            pf_tags = st.text_input("وسوم مفتاحية (مفصولة بفاصلة)", placeholder="متجر, واتساب, python, flask")

            if st.form_submit_button("➕ إضافة إلى profile.json", type="primary"):
                clean_url = pf_url.strip()
                if clean_url and not clean_url.startswith(("http://", "https://")):
                    clean_url = "https://" + clean_url
                if not pf_title.strip() or not clean_url or "." not in clean_url:
                    st.error("يرجى إدخال عنوان عمل ورابط صالح يبدأ بـ https://.")
                else:
                    links.append(
                        {
                            "title": pf_title.strip(),
                            "domain": pf_domain,
                            "url": clean_url,
                            "description": pf_desc.strip(),
                            "tags": [t.strip() for t in pf_tags.split(",") if t.strip()],
                        }
                    )
                    profile["portfolio_links"] = links
                    save_profile(profile)
                    st.success("✅ تمت إضافة نموذج العمل بنجاح.")
                    st.rerun()

    # --- 4.3 مفاتيح API وتيليجرام وإعدادات الأمان ---
    with set_tab3:
        st.caption(
            "تُحفظ هذه الإعدادات محلياً في `runtime_settings.json` (مستثنى من Git) دون تعديل ملفات الكود."
        )
        with st.form("api_settings_form"):
            st.markdown("##### 🤖 محرك Gemini API")
            gem_key = st.text_input(
                "مفتاح Gemini API (اتركه فارغاً لاستخدام الوضع الاحتياطي بالكلمات المفتاحية)",
                value=runtime_settings.get("gemini_api_key", ""),
                type="password",
            )
            gem_model = st.selectbox(
                "نموذج Gemini",
                options=["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
                index=(
                    ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"].index(
                        runtime_settings.get("gemini_model", "gemini-2.5-flash")
                    )
                    if runtime_settings.get("gemini_model") in {"gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"}
                    else 0
                ),
            )

            st.markdown("##### 📲 تنبيهات بوت تيليجرام (اختياري)")
            tg_enabled = st.checkbox(
                "تفعيل إشعارات تيليجرام الفورية للفرص الجديدة",
                value=bool(runtime_settings.get("telegram_enabled", False)),
            )
            tg_token = st.text_input(
                "Telegram Bot Token",
                value=runtime_settings.get("telegram_bot_token", ""),
                type="password",
            )
            tg_chat = st.text_input(
                "Telegram Chat ID",
                value=str(runtime_settings.get("telegram_chat_id", "")),
            )
            tg_min_score = st.slider(
                "أقل نسبة تطابق لإرسال تنبيه تيليجرام (%)",
                min_value=50,
                max_value=100,
                value=int(runtime_settings.get("telegram_min_score", 80)),
            )

            st.markdown("##### 🛡️ إعدادات الرصد وفواصل الأمان")
            s1, s2, s3 = st.columns(3)
            with s1:
                pages_in = st.number_input(
                    "عدد صفحات الرصد لكل منصة",
                    min_value=1,
                    max_value=5,
                    value=int(runtime_settings.get("scrape_pages", 2)),
                )
            with s2:
                d_min_in = st.number_input(
                    "أقل فاصل بين المشاريع (ثانية)",
                    min_value=15,
                    max_value=180,
                    value=int(runtime_settings.get("project_delay_min", 30)),
                )
            with s3:
                d_max_in = st.number_input(
                    "أكبر فاصل بين المشاريع (ثانية)",
                    min_value=30,
                    max_value=300,
                    value=int(runtime_settings.get("project_delay_max", 90)),
                )

            if st.form_submit_button("💾 حفظ إعدادات API والأمان", type="primary"):
                new_settings = {
                    "gemini_api_key": gem_key.strip(),
                    "gemini_model": gem_model,
                    "telegram_enabled": bool(tg_enabled),
                    "telegram_bot_token": tg_token.strip(),
                    "telegram_chat_id": tg_chat.strip(),
                    "telegram_min_score": int(tg_min_score),
                    "scrape_pages": int(pages_in),
                    "auto_refresh_minutes": 15,
                    "project_delay_min": int(d_min_in),
                    "project_delay_max": max(int(d_min_in), int(d_max_in)),
                }
                save_runtime_settings(new_settings)
                st.success("✅ تم حفظ الإعدادات بنجاح.")
                st.rerun()

        tc1, tc2 = st.columns(2)
        with tc1:
            if st.button("🧪 اختبار اتصال Gemini API", width="stretch"):
                ok, msg = test_gemini_connection()
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
        with tc2:
            if st.button("📨 إرسال رسالة اختبار لتيليجرام", width="stretch"):
                cur_s = load_runtime_settings()
                ok, msg = send_test_message(
                    cur_s.get("telegram_bot_token", ""),
                    cur_s.get("telegram_chat_id", ""),
                )
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
