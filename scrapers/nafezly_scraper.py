"""
راصد منصة نفذلي (Nafezly Scraper).
جميع محددات CSS مفصولة في أعلى الملف لسهولة الصيانة عند تحديث واجهة الموقع.
"""

from __future__ import annotations

import json
import time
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
# محددات CSS لمنصة نفذلي (مفصولة هنا لسهولة التحديث)
# =============================================================================
CSS_SELECTORS: dict[str, str] = {
    # صفحة قائمة المشاريع (https://nafezly.com/projects)
    "project_card": "div.project-box",
    "title_link": "a[href*='/project/']",
    "brief": "h3.naskh",
    "budget_icon": "span.fa-usd-circle",
    "duration_icon": "span.fa-business-time",
    "bids_icon": "span.fa-ballot",
    "time_icon": "span.fa-clock",
    "client_link": "a[data-profile-role='owner']",
    # صفحة تفاصيل المشروع
    "detail_description": "h2.naskh.font-2, h2.naskh",
    "detail_json_ld": "script[type='application/ld+json']",
}

NAFEZLY_BASE_URL = "https://nafezly.com"
NAFEZLY_PROJECTS_URL = "https://nafezly.com/projects"


class NafezlyScraper(BaseScraper):
    platform_key = "nafezly"
    platform_name_ar = "نفذلي"

    def parse_listing_html(self, html_text: str) -> list[ScrapedProject]:
        """تحليل صفحة قائمة المشاريع في نفذلي وإرجاع قائمة ScrapedProject."""
        soup = make_soup(html_text)
        cards = soup.select(CSS_SELECTORS["project_card"])
        projects: list[ScrapedProject] = []

        for card in cards:
            link_el = card.select_one(CSS_SELECTORS["title_link"])
            if not link_el or not link_el.get("href"):
                continue

            title = link_el.get_text(" ", strip=True)
            project_url = urljoin(NAFEZLY_BASE_URL, link_el["href"].strip()).split("?")[0]
            if not title or not project_url:
                continue

            brief_el = card.select_one(CSS_SELECTORS["brief"])
            brief = brief_el.get_text(" ", strip=True) if brief_el else ""

            # الميزانية
            budget_text = ""
            b_icon = card.select_one(CSS_SELECTORS["budget_icon"])
            if b_icon and b_icon.parent:
                budget_text = b_icon.parent.get_text(" ", strip=True)
            b_min, b_max = parse_budget_range(budget_text)

            # مدة التنفيذ
            duration_text = ""
            d_icon = card.select_one(CSS_SELECTORS["duration_icon"])
            if d_icon and d_icon.parent:
                duration_text = d_icon.parent.get_text(" ", strip=True)

            # عدد العروض
            bids_count = 0
            bids_icon = card.select_one(CSS_SELECTORS["bids_icon"])
            if bids_icon and bids_icon.parent:
                bids_count = parse_arabic_bids_count(bids_icon.parent.get_text(" ", strip=True))

            # وقت النشر
            pub_text = ""
            t_icon = card.select_one(CSS_SELECTORS["time_icon"])
            if t_icon and t_icon.parent:
                pub_text = t_icon.parent.get_text(" ", strip=True)
            pub_utc = parse_datetime_or_relative(pub_text)

            # صاحب المشروع
            client_name = ""
            for owner_el in card.select(CSS_SELECTORS["client_link"]):
                txt = owner_el.get_text(" ", strip=True)
                if txt:
                    client_name = txt
                    break

            projects.append(
                ScrapedProject(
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
                    client_name=client_name,
                )
            )

        return projects

    def scrape_projects(self, max_pages: int = 2) -> list[ScrapedProject]:
        """جلب أحدث المشاريع من نفذلي."""
        all_projects: list[ScrapedProject] = []
        seen_urls: set[str] = set()

        for page in range(1, max(1, max_pages) + 1):
            url = NAFEZLY_PROJECTS_URL if page == 1 else f"{NAFEZLY_PROJECTS_URL}?page={page}"
            html_text = self.fetch_html(url)
            page_items = self.parse_listing_html(html_text)
            for item in page_items:
                if item.project_url not in seen_urls:
                    seen_urls.add(item.project_url)
                    all_projects.append(item)
            if page < max_pages:
                time.sleep(1.2)

        return all_projects

    def parse_detail_html(self, html_text: str) -> dict[str, Any]:
        """تحليل صفحة تفاصيل مشروع في نفذلي (مع الاستفادة من JSON-LD إن توفر)."""
        soup = make_soup(html_text)

        desc_el = soup.select_one(CSS_SELECTORS["detail_description"])
        full_description = desc_el.get_text("\n", strip=True) if desc_el else ""
        skills: list[str] = []

        # استخراج المهارات والوصف الإضافي من JSON-LD المنظم
        for script_el in soup.select(CSS_SELECTORS["detail_json_ld"]):
            raw = (script_el.string or script_el.get_text() or "").strip()
            if not raw or "JobPosting" not in raw:
                continue
            try:
                # بعض صفحات JSON-LD تحتوي أسطراً جديدة خام داخل النص
                data = json.loads(raw, strict=False)
                if isinstance(data, dict) and data.get("@type") == "JobPosting":
                    if not full_description and data.get("description"):
                        full_description = str(data["description"]).strip()
                    raw_skills = data.get("skills", "")
                    if isinstance(raw_skills, str):
                        skills = [s.strip() for s in raw_skills.split(",") if s.strip()]
                    elif isinstance(raw_skills, list):
                        skills = [str(s).strip() for s in raw_skills if str(s).strip()]
                    break
            except json.JSONDecodeError:
                continue

        return {
            "full_description": full_description,
            "skills": skills,
        }

    def fetch_project_details(self, project_url: str) -> dict[str, Any]:
        html_text = self.fetch_html(project_url)
        return self.parse_detail_html(html_text)
