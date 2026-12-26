"""
اختبارات تحقق شاملة لوحدات المرحلة الأولى (Database, AI Engine, Scrapers, Safety Checks).
تشغيل:
    python -m unittest tests/test_core.py -v
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ai_engine import generate_proposal, keyword_evaluate, select_best_portfolio
from config import load_profile
from database import Database


class TestCoreSystem(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_radar.db"
        self.db = Database(self.db_path)
        self.profile = load_profile()

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_database_deduplication_and_double_submission_guard(self) -> None:
        sample = {
            "platform": "mostaql",
            "title": "تطوير متجر بسيط ببايثون وطلب عبر واتساب",
            "project_url": "https://mostaql.com/project/999001-test-store",
            "brief": "مطلوب متجر إلكتروني صغير ببايثون Flask وسلة تسوق",
            "bids_count": 3,
            "published_at_text": "منذ 10 دقائق",
        }
        pid1, is_new1 = self.db.upsert_project(sample)
        self.assertTrue(is_new1)

        sample["bids_count"] = 7
        pid2, is_new2 = self.db.upsert_project(sample)
        self.assertFalse(is_new2)
        self.assertEqual(pid1, pid2)

        stored = self.db.get_project_by_url(sample["project_url"])
        self.assertIsNotNone(stored)
        self.assertEqual(stored["bids_count"], 7)

        # منع التقديم المزدوج
        already, _ = self.db.is_already_submitted(sample["project_url"])
        self.assertFalse(already)

        self.db.record_submission(
            project_url=sample["project_url"],
            project_title=sample["title"],
            platform="mostaql",
            proposal_text="عرض تجريبي مكتمل يزيد عن الحد الأدنى المطلوب...",
            price=120,
            duration_days=5,
            portfolio_link="https://example.com/demo",
            mode="fill_only",
            status="filled",
        )
        already2, status2 = self.db.is_already_submitted(sample["project_url"])
        self.assertTrue(already2)
        self.assertEqual(status2, "filled")

    def test_keyword_evaluator_respects_level_and_voiceover_toggle(self) -> None:
        web_proj = {
            "platform": "nafezly",
            "title": "بناء لوحة تحكم Streamlit وتحليل بيانات Excel ببايثون",
            "brief": "نحتاج سكربت بايثون مع Streamlit لتحليل ملفات CSV وتصدير تقرير",
            "budget_min": 100,
            "budget_max": 250,
            "bids_count": 4,
            "published_at_utc": "",
        }
        res_web = keyword_evaluate(web_proj, self.profile)
        self.assertGreaterEqual(res_web["match_score"], 55)
        self.assertEqual(res_web["domain"], "web_python")
        self.assertFalse(res_web["is_too_complex"])

        # مشروع شركة ضخمة يجب استبعاده/خفض تقييمه
        enterprise_proj = {
            "platform": "mostaql",
            "title": "مطلوب فريق عمل متكامل لبناء نظام بنكي و ERP ضخم بدوام كامل",
            "brief": "شركات فقط وخبرة لا تقل عن 5 سنوات لتطوير تطبيق توصيل مثل أوبر",
            "budget_min": 5000,
            "budget_max": 10000,
            "bids_count": 30,
        }
        res_ent = keyword_evaluate(enterprise_proj, self.profile)
        self.assertTrue(res_ent["is_too_complex"])
        self.assertLess(res_ent["match_score"], 35)

        # التعليق الصوتي مغلق افتراضياً في profile.json
        vo_proj = {
            "platform": "mostaql",
            "title": "مطلوب تعليق صوتي بالعربية الفصحى لفيديو وثائقي",
            "brief": "نحتاج معلق صوتي لتسجيل سرد وثائقي وكتب صوتية",
            "bids_count": 3,
        }
        res_vo_off = keyword_evaluate(vo_proj, self.profile)
        self.assertNotEqual(res_vo_off["domain"], "voiceover")

        # تفعيل التعليق الصوتي يرفع تقييمه مباشرة
        prof_vo_on = load_profile()
        prof_vo_on["domains"]["voiceover"]["enabled"] = True
        res_vo_on = keyword_evaluate(vo_proj, prof_vo_on)
        self.assertEqual(res_vo_on["domain"], "voiceover")
        self.assertGreaterEqual(res_vo_on["match_score"], 55)

    def test_portfolio_selection_and_fallback_proposal(self) -> None:
        ai_proj = {
            "platform": "mostaql",
            "title": "بناء نموذج رؤية حاسوب YOLO مع OpenCV لكشف المنتجات",
            "brief": "مشروع بايثون لكشف الكائنات في الصور وعرض النتائج عبر Streamlit",
            "budget_text": "$100 - $250",
            "budget_min": 100,
            "budget_max": 250,
            "duration_text": "5 أيام",
            "domain": "ai_data",
        }
        pf = select_best_portfolio(ai_proj, self.profile)
        self.assertEqual(pf["domain"], "ai_data")

        # اختبار التوليد الاحتياطي بدون مفتاح API
        old_key = os.environ.pop("GEMINI_API_KEY", None)
        try:
            gen = generate_proposal(ai_proj, self.profile, include_portfolio_link=True)
            self.assertGreaterEqual(len(gen["proposal_text"]), 200)
            self.assertGreaterEqual(gen["price"], 25)
            self.assertGreaterEqual(gen["duration_days"], 1)
            # يجب ألا يتسرّب أي رابط تجريبي (example.com / your-username) إلى نص العرض
            self.assertNotIn("example.com", gen["proposal_text"])
            self.assertNotIn("your-username", gen["proposal_text"])
            self.assertEqual(gen["portfolio_link"], "")
            self.assertNotIn("1 أيام", gen["proposal_text"])
        finally:
            if old_key is not None:
                os.environ["GEMINI_API_KEY"] = old_key

    def test_arabic_grammar_and_subject_cleanup(self) -> None:
        from ai_engine import clean_project_subject, format_arabic_days

        self.assertEqual(format_arabic_days(1), "يوم واحد")
        self.assertEqual(format_arabic_days(2), "يومين")
        self.assertEqual(format_arabic_days(5), "5 أيام")
        self.assertEqual(format_arabic_days(14), "14 يوماً")
        self.assertEqual(
            clean_project_subject("مطلوب مبرمج لإنشاء بوت تليجرام"),
            "إنشاء بوت تليجرام",
        )
        self.assertEqual(
            clean_project_subject("مطلوب برمجة اسكريبت بايثون لبوت تليجرام"),
            "برمجة اسكريبت بايثون لبوت تليجرام",
        )
        self.assertNotIn("«", clean_project_subject("تصميم تطبيق «إدراك» على Figma"))


class TestScrapersParsing(unittest.TestCase):
    def test_scrapers_parse_sample_html(self) -> None:
        try:
            from scrapers.bahr_scraper import BahrScraper
            from scrapers.kafiil_scraper import KafiilScraper
            from scrapers.khamsat_scraper import KhamsatScraper
            from scrapers.mostaql_scraper import MostaqlScraper
            from scrapers.nafezly_scraper import NafezlyScraper
            from scrapers.ureed_scraper import UreedScraper
        except ImportError:
            self.skipTest("bs4/requests غير مثبتين في هذه البيئة بعد")

        m_html = """
        <table><tr class="project-row"><td class="row-td">
          <h2><a href="https://mostaql.com/project/12345-python-bot">برمجة سكربت بايثون</a></h2>
          <ul class="project__meta">
            <li><i class="fa fa-user"></i><bdi>أحمد</bdi></li>
            <li><time datetime="2026-12-25 15:00:00">منذ 5 دقائق</time></li>
            <li><span class="hsoub-file-signature-icon"></span> عرضان </li>
          </ul>
          <p class="project__brief"><a class="details-url" href="https://mostaql.com/project/12345-python-bot">سكربت لمعالجة ملفات اكسل</a></p>
        </td></tr></table>
        """
        m_items = MostaqlScraper().parse_listing_html(m_html)
        self.assertEqual(len(m_items), 1)
        self.assertEqual(m_items[0].bids_count, 2)
        self.assertEqual(m_items[0].client_name, "أحمد")

        n_html = """
        <div class="project-box">
          <a href="https://nafezly.com/project/60001-ai-agent">بناء وكيل ذكاء اصطناعي</a>
          <h3 class="naskh">نحتاج وكيل ذكاء اصطناعي بالبايثون</h3>
          <div><span><span class="fal fa-usd-circle"></span> 100 - 250 $</span></div>
          <div><span><span class="fal fa-business-time"></span> 4 أيام</span></div>
          <div><span><span class="fal fa-ballot"></span> 3 عروض</span></div>
          <div><span><span class="fal fa-clock"></span> منذ 12 دقيقة</span></div>
        </div>
        """
        n_items = NafezlyScraper().parse_listing_html(n_html)
        self.assertEqual(len(n_items), 1)
        self.assertEqual(n_items[0].budget_min, 100.0)
        self.assertEqual(n_items[0].budget_max, 250.0)
        self.assertEqual(n_items[0].bids_count, 3)

        k_html = """
        <div id="projects"><div class="project-box active">
          <div class="project-head"><div class="right"><div class="info">
            <a href="https://kafiil.com/project/26974-ai-app" class="name"><span class="tag">مفتوح</span> بناء تطبيق ذكاء اصطناعي</a>
            <div class="down">
              <a class="text user">سالم</a>
              <span class="text"><i class="far fa-clock"></i> منذ ساعة</span>
              <span class="text"><i class="fas fa-hand-holding-usd"></i> 6 عروض</span>
            </div>
          </div></div><div class="left"><p class="price">$100 - $250</p></div></div>
          <p class="info-content">مطلوب بناء أداة بايثون لتحليل الصور</p>
        </div></div>
        """
        k_items = KafiilScraper().parse_listing_html(k_html)
        self.assertEqual(len(k_items), 1)
        self.assertEqual(k_items[0].title, "بناء تطبيق ذكاء اصطناعي")
        self.assertEqual(k_items[0].bids_count, 6)
        self.assertEqual(k_items[0].budget_max, 250.0)

        kh_html = """
        <ol id="requests"><li class="row-item">
          <h3 class="topic-title"><a href="/requests/612800-python-script">برمجة سكربت أتمتة بالبايثون</a></h3>
          <p class="meta">
            <a class="user-link"><bdi>خالد</bdi></a>
            <time datetime="2026-12-25T15:51:44Z">منذ 20 دقيقة</time>
            <a href="/requests?category=programming">برمجة وتطوير</a>
            <a href="/requests/612800-python-script#proposals">لا عروض بعد</a>
          </p>
        </li></ol>
        """
        kh_items = KhamsatScraper().parse_listing_html(kh_html)
        self.assertEqual(len(kh_items), 1)
        self.assertEqual(kh_items[0].bids_count, 0)
        self.assertEqual(kh_items[0].project_url, "https://khamsat.com/requests/612800-python-script")

        b_html = """
        <article>
          <h3><a href="/projects/abc-123">تصميم صفحة هبوط ومتجر بسيط</a></h3>
          <p>مطلوب إنشاء صفحة هبوط سريعة ومتجر بسيط يربط الطلب عبر واتساب بشكل مباشر.</p>
          <span>750 - 1500 ريال</span><span>4 عروض</span><span>منذ ساعتين</span>
        </article>
        """
        b_items = BahrScraper().parse_listing_html(b_html)
        self.assertEqual(len(b_items), 1)
        self.assertEqual(b_items[0].bids_count, 4)
        self.assertEqual(b_items[0].budget_min, 200.0)

        u_html = """
        <div class="project-card">
          <h3><a href="/project/98765">Python Streamlit Dashboard</a></h3>
          <p>Need a small Streamlit dashboard for Excel reporting and automated charts.</p>
          <span>$150 - $300</span><span>5 proposals</span><span>2 hours ago</span>
        </div>
        """
        u_items = UreedScraper().parse_listing_html(u_html)
        self.assertEqual(len(u_items), 1)
        self.assertEqual(u_items[0].bids_count, 5)
        self.assertEqual(u_items[0].budget_max, 300.0)


class TestPWAAssetsAndServer(unittest.TestCase):
    def test_manifest_and_icons_exist_and_valid(self) -> None:
        import json

        static_dir = ROOT_DIR / "static"
        manifest_path = static_dir / "manifest.json"
        self.assertTrue(manifest_path.exists())
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(data.get("display"), "standalone")
        self.assertEqual(data.get("dir"), "rtl")
        self.assertEqual(data.get("lang"), "ar")
        icon_sizes = {icon.get("sizes") for icon in data.get("icons", [])}
        self.assertIn("192x192", icon_sizes)
        self.assertIn("512x512", icon_sizes)

        for rel in (
            "sw.js",
            "pwa-install.js",
            "favicon.ico",
            "apple-touch-icon.png",
            "404.html",
            "offline.html",
            "icons/icon-192.png",
            "icons/icon-512.png",
            "icons/icon-maskable-512.png",
            "icons/og-card.png",
        ):
            p = static_dir / rel
            self.assertTrue(p.exists(), f"Missing PWA asset: {rel}")
            self.assertGreater(p.stat().st_size, 100, f"Empty asset: {rel}")

    def test_head_injection_contains_seo_and_pwa_tags(self) -> None:
        try:
            from server import _inject_pwa_head
        except ImportError:
            self.skipTest("streamlit/starlette غير مثبتين")

        sample = '<!doctype html><html lang="en"><head><title>Streamlit</title><link rel="shortcut icon" href="./favicon.png"></head><body></body></html>'
        out = _inject_pwa_head(sample)
        self.assertIn('<html lang="ar" dir="rtl">', out)
        self.assertIn('href="/manifest.json"', out)
        self.assertIn('name="theme-color"', out)
        self.assertIn('rel="apple-touch-icon"', out)
        self.assertIn('property="og:title"', out)
        self.assertIn('src="/pwa-install.js"', out)


if __name__ == "__main__":
    unittest.main()
