"""
مشغّل جلسات التقديم الآمن عبر Playwright Persistent Context.
- يحفظ الجلسة في browser_profile/ بدون أي كلمات مرور في الكود.
- يتحقق من SQLite لمنع التقديم المزدوج على أي رابط.
- يطبّق الفواصل العشوائية بين المشاريع (30 - 90 ثانية).
- يعمل في خيط خلفي آمن متوافق مع Streamlit على Windows.
"""

from __future__ import annotations

import asyncio
import random
import sys
import threading
import time
from typing import Iterable

from config import (
    BROWSER_PROFILE_DIR,
    PLATFORMS,
    PROJECT_DELAY_MAX_SEC,
    PROJECT_DELAY_MIN_SEC,
    load_runtime_settings,
)
from database import Database
from submitters import SUBMITTER_REGISTRY
from submitters.base import BidTask, BiddingSessionControl, SubmitResult


def _ensure_windows_proactor_policy() -> None:
    if sys.platform.startswith("win"):
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        except Exception:
            pass


def _launch_persistent_context(playwright):
    """
    تشغيل متصفح Chromium بملف جلسة دائم (browser_profile/).
    يستخدم Chromium المثبّت عبر Playwright، وفي حال عدم تثبيته بعد يحاول تلقائياً
    استخدام Chrome أو Microsoft Edge المثبّت على Windows لتوفير تحميل 150+ MB.
    """
    BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    common_kwargs = {
        "user_data_dir": str(BROWSER_PROFILE_DIR),
        "headless": False,
        "locale": "ar-SA",
        "viewport": {"width": 1320, "height": 860},
        "args": [
            "--start-maximized",
            "--disable-blink-features=AutomationControlled",
        ],
    }

    last_err: Exception | None = None
    for channel in (None, "chrome", "msedge"):
        try:
            if channel is None:
                return playwright.chromium.launch_persistent_context(**common_kwargs)
            return playwright.chromium.launch_persistent_context(channel=channel, **common_kwargs)
        except Exception as exc:
            last_err = exc
            continue

    raise RuntimeError(
        f"تعذر تشغيل Chromium أو Chrome أو Edge. نفّذ (playwright install chromium). التفاصيل: {last_err}"
    )


def _run_batch_worker(
    tasks: list[BidTask],
    control: BiddingSessionControl,
    db: Database,
) -> None:
    _ensure_windows_proactor_policy()
    settings = load_runtime_settings()
    delay_min = max(10, int(settings.get("project_delay_min", int(PROJECT_DELAY_MIN_SEC))))
    delay_max = max(delay_min, int(settings.get("project_delay_max", int(PROJECT_DELAY_MAX_SEC))))

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        control.add_log(
            "❌ مكتبة Playwright غير مثبتة. نفّذ: pip install playwright && playwright install chromium",
            level="error",
        )
        control.finish()
        return

    any_fill_only_done = False

    try:
        control.add_log(
            f"🌐 فتح متصفح Chromium بملف الجلسة الدائم ({BROWSER_PROFILE_DIR.name}/)..."
        )
        with sync_playwright() as p:
            context = _launch_persistent_context(p)
            try:
                for idx, task in enumerate(tasks, start=1):
                    if control.is_stopped():
                        control.add_log("تم إيقاف الدفعة قبل إكمال بقية المشاريع.", level="warning")
                        break

                    control.set_progress(idx, task.project_title)

                    # 1. قاعدة أمان إلزامية: منع التقديم المزدوج عبر SQLite
                    already, prev_status = db.is_already_submitted(task.project_url)
                    if already:
                        msg = f"تم التجاوز لمنع التكرار — سبق التقديم على هذا الرابط (الحالة: {prev_status})."
                        control.add_log(f"🛡️ {task.project_title}: {msg}", level="warning")
                        control.add_result(
                            SubmitResult(
                                project_url=task.project_url,
                                platform=task.platform,
                                status="skipped_duplicate",
                                message=msg,
                            )
                        )
                        continue

                    submitter_cls = SUBMITTER_REGISTRY.get(task.platform)
                    if not submitter_cls:
                        msg = f"لا توجد وحدة تقديم مفعّلة للمنصة: {task.platform}"
                        control.add_log(f"❌ {msg}", level="error")
                        res = SubmitResult(task.project_url, task.platform, "failed", msg)
                        control.add_result(res)
                        db.record_submission(
                            project_url=task.project_url,
                            project_title=task.project_title,
                            platform=task.platform,
                            proposal_text=task.proposal_text,
                            price=task.price,
                            duration_days=task.duration_days,
                            portfolio_link=task.portfolio_link,
                            mode=task.mode,
                            status="failed",
                            error_reason=msg,
                        )
                        continue

                    # في وضع Fill-Only نفتح كل مشروع في تبويب منفصل ليبقى جاهزاً لمراجعة المستخدم
                    if task.mode == "fill_only":
                        page = context.new_page()
                    else:
                        page = context.pages[0] if context.pages else context.new_page()

                    submitter = submitter_cls()
                    try:
                        res = submitter.submit_bid(page, task, control)
                    except Exception as exc:
                        res = SubmitResult(
                            project_url=task.project_url,
                            platform=task.platform,
                            status="failed",
                            message=f"خطأ غير متوقع أثناء التقديم: {exc}",
                        )
                        control.add_log(f"❌ {task.project_title}: {res.message}", level="error")

                    control.add_result(res)

                    if res.status in {"filled", "submitted", "failed"}:
                        db.record_submission(
                            project_url=task.project_url,
                            project_title=task.project_title,
                            platform=task.platform,
                            proposal_text=task.proposal_text,
                            price=task.price,
                            duration_days=task.duration_days,
                            portfolio_link=task.portfolio_link,
                            mode=task.mode,
                            status=res.status,
                            error_reason="" if res.status in {"filled", "submitted"} else res.message,
                        )
                    if res.status == "filled":
                        any_fill_only_done = True

                    # 2. فاصل عشوائي بشري بين المشاريع (30 - 90 ثانية)
                    if idx < len(tasks) and not control.is_stopped():
                        wait_sec = random.randint(delay_min, delay_max)
                        control.add_log(
                            f"⏳ فاصل أمان بشري لمدة {wait_sec} ثانية قبل الانتقال للمشروع التالي..."
                        )
                        deadline = time.time() + wait_sec
                        while time.time() < deadline:
                            if control.is_stopped():
                                break
                            time.sleep(0.5)

                # في وضع Fill-Only نبقي المتصفح مفتوحاً ليراجع المستخدم التبويبات ويضغط إرسال بنفسه
                if any_fill_only_done and not control.is_stopped():
                    control.wait_until_browser_closed_by_user(
                        "👀 تمت تعبئة جميع المشاريع المحددة. راجع التبويبات المفتوحة في المتصفح واضغط إرسال بنفسك، "
                        "ثم اضغط زر «إنهاء وإغلاق المتصفح» هنا عند الانتهاء."
                    )
            finally:
                try:
                    context.close()
                except Exception:
                    pass
    except Exception as exc:
        control.add_log(f"❌ تعذر تشغيل المتصفح: {exc}", level="error")
    finally:
        control.add_log("🏁 انتهت جلسة التقديم.")
        control.finish()


def start_bidding_batch(
    tasks: list[BidTask],
    control: BiddingSessionControl,
    db: Database,
) -> threading.Thread:
    """بدء جلسة التقديم للمشاريع المحددة فقط في خيط خلفي آمن."""
    control.reset(total_tasks=len(tasks))
    t = threading.Thread(
        target=_run_batch_worker,
        args=(tasks, control, db),
        daemon=True,
        name="smart-bidder-worker",
    )
    t.start()
    return t


def open_manual_login_session(
    platform_keys: Iterable[str] = ("mostaql", "nafezly"),
    control: BiddingSessionControl | None = None,
) -> threading.Thread:
    """
    فتح المتصفح الدائم (browser_profile/) لمرة واحدة ليسجّل المستخدم دخوله يدوياً
    في المنصات دون تخزين أي كلمة مرور في الكود.
    """
    ctrl = control or BiddingSessionControl()
    ctrl.reset(total_tasks=0)

    def _login_worker() -> None:
        _ensure_windows_proactor_policy()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            ctrl.add_log(
                "❌ مكتبة Playwright غير مثبتة. نفّذ: pip install playwright && playwright install chromium",
                level="error",
            )
            ctrl.finish()
            return

        try:
            ctrl.add_log("🔐 فتح نافذة المتصفح لتسجيل الدخول اليدوي وحفظ الجلسة...")
            with sync_playwright() as p:
                context = _launch_persistent_context(p)
                try:
                    first = True
                    for key in platform_keys:
                        url = PLATFORMS.get(key, {}).get("login_url")
                        if not url:
                            continue
                        page = context.pages[0] if (first and context.pages) else context.new_page()
                        first = False
                        try:
                            page.goto(url, wait_until="domcontentloaded", timeout=30000)
                        except Exception:
                            pass
                    ctrl.wait_until_browser_closed_by_user(
                        "🔐 سجّل دخولك يدوياً في تبويبات مستقل ونفذلي داخل المتصفح، "
                        "ثم اضغط زر «إنهاء وإغلاق المتصفح» لحفظ الجلسة في browser_profile/."
                    )
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass
        except Exception as exc:
            ctrl.add_log(f"❌ خطأ أثناء فتح متصفح تسجيل الدخول: {exc}", level="error")
        finally:
            ctrl.add_log("✅ تم حفظ جلسة المتصفح بنجاح.")
            ctrl.finish()

    t = threading.Thread(target=_login_worker, daemon=True, name="manual-login-worker")
    t.start()
    return t
