"""
راصد منصة خمسات — قسم طلبات الخدمات غير الموجودة (Khamsat Requests Scraper).
جميع محددات CSS مفصولة في أعلى الملف لسهولة الصيانة والتحديث.
"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urljoin

from scrapers.base import (
    BaseScraper,
    ScrapedProject,
    make_soup,
    parse_arabic_bids_count,
    parse_datetime_or_relative,
)

# =============================================================================
# محددات CSS لقسم طلبات الخدمات غير الموجودة في خمسات (مفصولة بالأعلى)
# =============================================================================
CSS_SELECTORS: dict[str, str] = {
    # صفحة الطلبات (https://khamsat.com/requests)
    "request_row": "ol#requests li.row-item, li.row-item",
    "title_link": "h3.topic-title a[href*='/requests/'], a[href*='/requests/']",
    "client_name": "p.meta a.user-link bdi, p.meta a.user-link",
    "published_time": "p.meta time",
    "category_link": "p.meta a[href*='?category=']",
    "proposals_link": "p.meta a[href*='#proposals']",
    # صفحة تفاصيل الطلب
    "detail_description": "section.topic-main .post-text, .post-text",
}

KHAMSAT_BASE_URL = "https://khamsat.com"
KHAMSAT_REQUESTS_URL = "https://khamsat.com/requests"


class KhamsatScraper(BaseScraper):
    platform_key = "khamsat"
    platform_name_ar = "خمسات (طلبات غير موجودة)"

    def parse_listing_html(self, html_text: str) -> list[ScrapedProject]:
        """تحليل قائمة طلبات الخدمات غير الموجودة في خمسات."""
        soup = make_soup(html_text)
        rows = soup.select(CSS_SELECTORS["request_row"])
        projects: list[ScrapedProject] = []

        for row in rows:
            link_el = row.select_one(CSS_SELECTORS["title_link"])
            if not link_el or not link_el.get("href"):
                continue

            title = link_el.get_text(" ", strip=True)
            href = link_el["href"].strip().split("#")[0]
            project_url = urljoin(KHAMSAT_BASE_URL, href).split("?")[0]
            if not title or not project_url:
                continue

            # صاحب الطلب
            client_el = row.select_one(CSS_SELECTORS["client_name"])
            client_name = client_el.get_text(" ", strip=True) if client_el else ""

            # وقت النشر
            time_el = row.select_one(CSS_SELECTORS["published_time"])
            pub_text = time_el.get_text(" ", strip=True) if time_el else ""
            iso_attr = str(time_el.get("datetime", "")).strip() if time_el else ""
            pub_utc = parse_datetime_or_relative(pub_text, iso_attr)

            # التصنيف (نحفظه كمهارة ومختصر مبدئي)
            cat_el = row.select_one(CSS_SELECTORS["category_link"])
            cat_text = cat_el.get_text(" ", strip=True) if cat_el else ""
            skills = [cat_text] if cat_text else []

            # عدد العروض
            bids_count = 0
            prop_el = row.select_one(CSS_SELECTORS["proposals_link"])
            if prop_el:
                bids_count = parse_arabic_bids_count(prop_el.get_text(" ", strip=True))

            projects.append(
                ScrapedProject(
                    platform=self.platform_key,
                    title=title,
                    project_url=project_url,
                    brief=f"تصنيف الطلب في خمسات: {cat_text}" if cat_text else "",
                    budget_text="حسب الخدمة (يبدأ من $5)",
                    bids_count=bids_count,
                    published_at_text=pub_text,
                    published_at_utc=pub_utc,
                    client_name=client_name,
                    skills=skills,
                )
            )

        return projects

    def scrape_projects(self, max_pages: int = 2) -> list[ScrapedProject]:
        """جلب أحدث طلبات الخدمات غير الموجودة من خمسات (العامة + تصنيفات البرمجة والذكاء الاصطناعي)."""
        all_projects: list[ScrapedProject] = []
        seen_urls: set[str] = set()

        # الصفحة الرئيسية للطلبات + تصنيفات ذات أولوية عالية لمهاراتك
        target_urls = [
            KHAMSAT_REQUESTS_URL,
            f"{KHAMSAT_REQUESTS_URL}?category=programming",
            f"{KHAMSAT_REQUESTS_URL}?category=ai-machine-learning",
        ][: max(1, min(max_pages + 1, 3))]

        for idx, url in enumerate(target_urls):
            html_text = self.fetch_html(url)
            for item in self.parse_listing_html(html_text):
                if item.project_url not in seen_urls:
                    seen_urls.add(item.project_url)
                    all_projects.append(item)
            if idx < len(target_urls) - 1:
                time.sleep(1.2)

        return all_projects

    def parse_detail_html(self, html_text: str) -> dict[str, Any]:
        """تحليل صفحة تفاصيل طلب خدمة في خمسات."""
        soup = make_soup(html_text)
        desc_el = soup.select_one(CSS_SELECTORS["detail_description"])
        full_description = desc_el.get_text("\n", strip=True) if desc_el else ""
        return {
            "full_description": full_description,
            "skills": [],
        }

    def fetch_project_details(self, project_url: str) -> dict[str, Any]:
        html_text = self.fetch_html(project_url)
        return self.parse_detail_html(html_text)
