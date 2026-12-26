"""
منسّق الرصد الذكي (Scraper Manager).
- يشغّل كل منصة داخل try/except مستقل حتى لا يوقف خطأ موقع واحد عمل البقية.
- يمنع التكرار عبر SQLite، يقيّم الفرص الجديدة بـ ai_engine، ويرسل تنبيهات تيليجرام للفرص >= 80%.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from ai_engine import evaluate_project, keyword_evaluate
from config import PLATFORMS, load_profile, load_runtime_settings
from database import Database
from notifier import send_telegram_alert
from scrapers import SCRAPER_REGISTRY


def enrich_single_project(db: Database, project: dict[str, Any]) -> dict[str, Any]:
    """
    جلب التفاصيل الكاملة لمشروع محدد (الوصف الكامل، الميزانية، المدة، المهارات)
    وحفظها في قاعدة البيانات قبل توليد العرض.
    """
    if project.get("full_description") and project.get("budget_text"):
        return project

    platform = project.get("platform", "")
    scraper_cls = SCRAPER_REGISTRY.get(platform)
    if not scraper_cls:
        return project

    try:
        scraper = scraper_cls()
        details = scraper.fetch_project_details(project["project_url"])
        db.update_project_details(
            project["project_url"],
            full_description=details.get("full_description", ""),
            budget_text=details.get("budget_text", ""),
            budget_min=details.get("budget_min"),
            budget_max=details.get("budget_max"),
            duration_text=details.get("duration_text", ""),
            skills=details.get("skills"),
        )
        updated = db.get_project_by_url(project["project_url"])
        return updated or project
    except Exception:
        return project


def run_radar_scan(
    db: Database,
    platforms: list[str] | None = None,
    *,
    max_pages: int | None = None,
    enrich_mostaql_matches: bool = True,
    progress_callback: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    تشغيل دورة رصد كاملة للمنصات المختارة.
    يُرجع ملخصاً تفصيلياً لكل منصة (الجديد، المحدّث، التنبيهات، وأي أخطاء معزولة).
    """
    settings = load_runtime_settings()
    profile = load_profile()
    pages = max_pages or int(settings.get("scrape_pages", 2))
    target_platforms = platforms or list(SCRAPER_REGISTRY.keys())

    summary: dict[str, Any] = {
        "total_fetched": 0,
        "new_count": 0,
        "updated_count": 0,
        "high_match_new": 0,
        "telegram_sent": 0,
        "platform_results": {},
    }

    def log(msg: str) -> None:
        if progress_callback:
            progress_callback(msg)

    for platform_key in target_platforms:
        p_name = PLATFORMS.get(platform_key, {}).get("name_ar", platform_key)
        scraper_cls = SCRAPER_REGISTRY.get(platform_key)
        if not scraper_cls:
            summary["platform_results"][platform_key] = {
                "ok": False,
                "fetched": 0,
                "new": 0,
                "error": f"المنصة ({p_name}) غير مفعّلة في المرحلة الأولى بعد.",
            }
            continue

        log(f"جاري رصد أحدث الفرص من منصة {p_name}...")
        try:
            scraper = scraper_cls()
            items = scraper.scrape_projects(max_pages=pages)
            new_in_platform = 0

            for idx, item in enumerate(items):
                data = item.to_dict()
                _, is_new = db.upsert_project(data)
                if not is_new:
                    summary["updated_count"] += 1
                    continue

                new_in_platform += 1
                summary["new_count"] += 1

                # في مستقل: الميزانية تظهر في صفحة التفاصيل، لذا نجلبها تلقائياً للفرص المرشحة فقط
                if enrich_mostaql_matches and platform_key == "mostaql":
                    pre_eval = keyword_evaluate(data, profile)
                    if pre_eval["keyword_score"] >= 30:
                        try:
                            details = scraper.fetch_project_details(data["project_url"])
                            db.update_project_details(
                                data["project_url"],
                                full_description=details.get("full_description", ""),
                                budget_text=details.get("budget_text", ""),
                                budget_min=details.get("budget_min"),
                                budget_max=details.get("budget_max"),
                                duration_text=details.get("duration_text", ""),
                                skills=details.get("skills"),
                            )
                            data.update(
                                {
                                    k: v
                                    for k, v in details.items()
                                    if v not in (None, "", [])
                                }
                            )
                            time.sleep(0.6)
                        except Exception:
                            pass

                # التقييم الذكي (Gemini مع وضع احتياطي بالكلمات المفتاحية)
                eval_res = evaluate_project(data, profile)
                db.update_project_evaluation(
                    data["project_url"],
                    domain=eval_res["domain"],
                    keyword_score=eval_res["keyword_score"],
                    match_score=eval_res["match_score"],
                    match_reason=eval_res["match_reason"],
                    is_too_complex=eval_res["is_too_complex"],
                )
                data.update(eval_res)

                min_alert = int(settings.get("telegram_min_score", 80))
                if eval_res["match_score"] >= min_alert:
                    summary["high_match_new"] += 1
                    ok, _ = send_telegram_alert(data)
                    if ok:
                        db.mark_telegram_notified(data["project_url"])
                        summary["telegram_sent"] += 1

                if (idx + 1) % 10 == 0:
                    log(f"{p_name}: تم فحص {idx + 1} من {len(items)} مشروع...")

            summary["total_fetched"] += len(items)
            summary["platform_results"][platform_key] = {
                "ok": True,
                "fetched": len(items),
                "new": new_in_platform,
                "error": "",
            }
            log(f"انتهى رصد {p_name}: {len(items)} مشروع (منها {new_in_platform} جديد).")

        except Exception as exc:
            summary["platform_results"][platform_key] = {
                "ok": False,
                "fetched": 0,
                "new": 0,
                "error": str(exc),
            }
            log(f"⚠️ خطأ معزول في منصة {p_name}: {exc}")

    return summary
