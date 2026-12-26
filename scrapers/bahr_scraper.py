"""
راصد منصة بحر السعودية (Bahr.sa Scraper).
يعتمد موقع بحر على Next.js (تحميل ديناميكي عبر JavaScript)، لذلك يحاول أولاً التحليل
السريع ثم يستخدم Playwright تلقائياً لجلب البطاقات المصيّرة في المتصفح.
جميع محددات CSS مفصولة في أعلى الملف لسهولة الصيانة والتحديث.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

from scrapers.base import (
    BaseScraper,
    ScrapedProject,
    make_soup,
    parse_arabic_bids_count,
    parse_budget_range,
    parse_datetime_or_relative,
)

# =============================================================================
# محددات CSS لمنصة بحر (مفصولة هنا لسهولة الصيانة)
# =============================================================================
CSS_SELECTORS: dict[str, str] = {
    # بطاقات المشاريع بعد تصيير Next.js في https://bahr.sa/projects
    "project_card": "article, [data-testid*='project'], div[class*='project-card'], div[class*='ProjectCard']",
    "project_link": "a[href*='/projects/']",
    "title": "h2, h3, h4, a[href*='/projects/']",
    "brief": "p",
    "skills": "[class*='tag'], [class*='chip'], [class*='skill'], [class*='badge']",
    # صفحة تفاصيل المشروع
    "detail_description": "main p, [class*='description'], article",
}

BAHR_BASE_URL = "https://bahr.sa"
BAHR_PROJECTS_URL = "https://bahr.sa/projects"
SAR_TO_USD_RATE = 3.75

_EXCLUDED_PATHS = ("/projects/create", "/projects/new", "/projects/my", "/projects?")


def _is_valid_bahr_project_href(href: str) -> bool:
    if not href or "/projects/" not in href:
        return False
    clean = href.split("?")[0].rstrip("/")
    if clean.endswith("/projects"):
        return False
    return not any(excl in clean for excl in _EXCLUDED_PATHS)


class BahrScraper(BaseScraper):
    platform_key = "bahr"
    platform_name_ar = "بحر"

    def _extract_card_data(self, card, seen_urls: set[str]) -> ScrapedProject | None:
        link_el = None
        for a in card.select(CSS_SELECTORS["project_link"]):
            href = str(a.get("href") or "").strip()
            if _is_valid_bahr_project_href(href):
                link_el = a
                break
        if not link_el:
            return None

        project_url = urljoin(BAHR_BASE_URL, str(link_el["href"]).strip()).split("?")[0]
        if project_url in seen_urls:
            return None

        title_el = card.select_one("h2, h3, h4") or link_el
        title = title_el.get_text(" ", strip=True)
        if not title or len(title) < 4:
            title = link_el.get_text(" ", strip=True)
        if not title or len(title) < 4:
            return None

        # استخراج الوصف والميزانية وعدد العروض والوقت من نص البطاقة بمرونة عالية
        paragraphs = [p.get_text(" ", strip=True) for p in card.select("p") if len(p.get_text(strip=True)) >= 20]
        brief = paragraphs[0] if paragraphs else ""

        full_text = card.get_text(" | ", strip=True)

        # الميزانية (بالريال السعودي عادة في بحر)
        budget_text = ""
        b_match = re.search(
            r"(\d[\d,\.]*\s*(?:-|إلى|الى)\s*\d[\d,\.]*\s*(?:ريال|ر\.س|SAR|\$)|\d[\d,\.]*\s*(?:ريال|ر\.س|SAR|\$))",
            full_text,
        )
        if b_match:
            budget_text = b_match.group(1).strip()
        raw_min, raw_max = parse_budget_range(budget_text)
        # تحويل تقريبي للدولار في حقول المقارنة الرقمية مع بقاء النص الأصلي بالريال
        if any(cur in budget_text for cur in ("ريال", "ر.س", "SAR")):
            b_min = round(raw_min / SAR_TO_USD_RATE, 1) if raw_min is not None else None
            b_max = round(raw_max / SAR_TO_USD_RATE, 1) if raw_max is not None else None
        else:
            b_min, b_max = raw_min, raw_max

        # عدد العروض
        bids_count = 0
        bids_match = re.search(r"(\d+\s*(?:عرض|عروض|مقترح)|عرض واحد|عرضان|لا توجد عروض)", full_text)
        if bids_match:
            bids_count = parse_arabic_bids_count(bids_match.group(1))

        # وقت النشر
        pub_text = ""
        time_match = re.search(r"(منذ\s+[^|،\n]{2,25})", full_text)
        if time_match:
            pub_text = time_match.group(1).strip()
        pub_utc = parse_datetime_or_relative(pub_text)

        # المدة
        duration_text = ""
        dur_match = re.search(r"(\d+\s*(?:يوم|أيام|ايام|أسبوع|أسابيع|شهر|أشهر))", full_text)
        if dur_match:
            duration_text = dur_match.group(1).strip()

        seen_urls.add(project_url)
        return ScrapedProject(
            platform=self.platform_key,
            title=title,
            project_url=project_url,
            brief=brief,
            budget_text=budget_text,
            budget_min=b_min,
            budget_max=b_max,
            duration_text=duration_text,
            bids_count=bids_count,
            published_at_text=pub_text,
            published_at_utc=pub_utc,
        )

    def parse_listing_html(self, html_text: str) -> list[ScrapedProject]:
        """تحليل HTML المصيّر لصفحة مشاريع بحر."""
        soup = make_soup(html_text)
        projects: list[ScrapedProject] = []
        seen_urls: set[str] = set()

        # المحاولة الأولى: البطاقات الدلالية
        for card in soup.select(CSS_SELECTORS["project_card"]):
            item = self._extract_card_data(card, seen_urls)
            if item:
                projects.append(item)

        # المحاولة الاحتياطية: تتبع كل رابط /projects/<id> إلى الحاوية الأقرب
        if not projects:
            for a in soup.select(CSS_SELECTORS["project_link"]):
                href = str(a.get("href") or "").strip()
                if not _is_valid_bahr_project_href(href):
                    continue
                container = a.find_parent(["article", "li", "section", "div"])
                if container:
                    item = self._extract_card_data(container, seen_urls)
                    if item:
                        projects.append(item)

        return projects

    def scrape_projects(self, max_pages: int = 1) -> list[ScrapedProject]:
        """
        جلب أحدث مشاريع منصة بحر:
        يجرب أولاً الطلب السريع، وبما أن بحر Next.js SPA يعتمد على JS ينتقل تلقائياً إلى Playwright.
        """
        try:
            raw_html = self.fetch_html(BAHR_PROJECTS_URL)
            quick_items = self.parse_listing_html(raw_html)
            if quick_items:
                return quick_items
        except Exception:
            pass

        rendered_html = self.fetch_html_with_playwright(
            BAHR_PROJECTS_URL,
            wait_selector="a[href*='/projects/']",
            wait_ms=4500,
        )
        return self.parse_listing_html(rendered_html)

    def parse_detail_html(self, html_text: str) -> dict[str, Any]:
        soup = make_soup(html_text)
        paragraphs = [
            p.get_text(" ", strip=True)
            for p in soup.select(CSS_SELECTORS["detail_description"])
            if len(p.get_text(strip=True)) >= 25
        ]
        full_description = "\n".join(dict.fromkeys(paragraphs))[:3000]
        return {
            "full_description": full_description,
            "skills": [],
        }

    def fetch_project_details(self, project_url: str) -> dict[str, Any]:
        rendered_html = self.fetch_html_with_playwright(project_url, wait_ms=3500)
        return self.parse_detail_html(rendered_html)
