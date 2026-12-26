"""
راصد منصة مستقل (Mostaql Scraper).
جميع محددات CSS مفصولة في أعلى الملف لسهولة الصيانة عند تحديث واجهة الموقع.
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
    parse_budget_range,
    parse_datetime_or_relative,
)

# =============================================================================
# محددات CSS لمنصة مستقل (مفصولة هنا لسهولة التحديث)
# =============================================================================
CSS_SELECTORS: dict[str, str] = {
    # صفحة قائمة المشاريع (https://mostaql.com/projects)
    "project_row": "tr.project-row",
    "title_link": "h2 a[href*='/project/']",
    "brief": "p.project__brief a.details-url, p.project__brief",
    "published_time": "ul.project__meta time",
    "client_icon": "ul.project__meta i.fa-user",
    "bids_icon": "ul.project__meta .hsoub-file-signature-icon",
    "meta_items": "ul.project__meta li",
    # صفحة تفاصيل المشروع
    "detail_description": "#projectDetailsTab .carda__content, .project__description, .carda__content",
    "detail_meta_rows": "#project-meta-panel .meta-row",
    "detail_meta_label": ".meta-label",
    "detail_meta_value": ".meta-value",
    "detail_budget": "[data-type='project-budget_range']",
    "detail_skills": "ul.skills li.skills__item a.tag",
}

MOSTAQL_BASE_URL = "https://mostaql.com"
MOSTAQL_PROJECTS_URL = "https://mostaql.com/projects"


class MostaqlScraper(BaseScraper):
    platform_key = "mostaql"
    platform_name_ar = "مستقل"

    def parse_listing_html(self, html_text: str) -> list[ScrapedProject]:
        """تحليل صفحة قائمة المشاريع في مستقل وإرجاع قائمة ScrapedProject."""
        soup = make_soup(html_text)
        rows = soup.select(CSS_SELECTORS["project_row"])
        projects: list[ScrapedProject] = []

        for row in rows:
            link_el = row.select_one(CSS_SELECTORS["title_link"])
            if not link_el or not link_el.get("href"):
                continue

            title = link_el.get_text(" ", strip=True)
            project_url = urljoin(MOSTAQL_BASE_URL, link_el["href"].strip()).split("?")[0]
            if not title or not project_url:
                continue

            # الوصف المختصر
            brief_el = row.select_one(CSS_SELECTORS["brief"])
            brief = brief_el.get_text(" ", strip=True) if brief_el else ""

            # وقت النشر
            time_el = row.select_one(CSS_SELECTORS["published_time"])
            pub_text = " ".join(time_el.get_text(" ", strip=True).split()) if time_el else ""
            iso_attr = str(time_el.get("datetime", "")).strip() if time_el else ""
            pub_utc = parse_datetime_or_relative(pub_text, iso_attr)

            # اسم صاحب المشروع
            client_name = ""
            user_icon = row.select_one(CSS_SELECTORS["client_icon"])
            if user_icon and user_icon.parent:
                bdi = user_icon.parent.find("bdi")
                client_name = (
                    bdi.get_text(" ", strip=True)
                    if bdi
                    else user_icon.parent.get_text(" ", strip=True)
                )

            # عدد العروض
            bids_count = 0
            bids_icon = row.select_one(CSS_SELECTORS["bids_icon"])
            if bids_icon and bids_icon.parent:
                bids_count = parse_arabic_bids_count(bids_icon.parent.get_text(" ", strip=True))
            else:
                for li in row.select(CSS_SELECTORS["meta_items"]):
                    txt = li.get_text(" ", strip=True)
                    if "عرض" in txt or "عروض" in txt:
                        bids_count = parse_arabic_bids_count(txt)
                        break

            projects.append(
                ScrapedProject(
                    platform=self.platform_key,
                    title=title,
                    project_url=project_url,
                    brief=brief,
                    bids_count=bids_count,
                    published_at_text=pub_text,
                    published_at_utc=pub_utc,
                    client_name=client_name,
                )
            )

        return projects

    def scrape_projects(self, max_pages: int = 2) -> list[ScrapedProject]:
        """جلب أحدث المشاريع المفتوحة من مستقل."""
        all_projects: list[ScrapedProject] = []
        seen_urls: set[str] = set()

        for page in range(1, max(1, max_pages) + 1):
            url = f"{MOSTAQL_PROJECTS_URL}?page={page}&sort=latest"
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
        """تحليل صفحة تفاصيل مشروع في مستقل."""
        soup = make_soup(html_text)

        desc_el = soup.select_one(CSS_SELECTORS["detail_description"])
        full_description = desc_el.get_text("\n", strip=True) if desc_el else ""

        budget_text = ""
        duration_text = ""
        bids_count: int | None = None

        budget_el = soup.select_one(CSS_SELECTORS["detail_budget"])
        if budget_el:
            budget_text = budget_el.get_text(" ", strip=True)

        for row in soup.select(CSS_SELECTORS["detail_meta_rows"]):
            label_el = row.select_one(CSS_SELECTORS["detail_meta_label"])
            val_el = row.select_one(CSS_SELECTORS["detail_meta_value"])
            if not label_el or not val_el:
                continue
            label = label_el.get_text(" ", strip=True)
            val = val_el.get_text(" ", strip=True)
            if "الميزانية" in label and not budget_text:
                budget_text = val
            elif "مدة التنفيذ" in label:
                duration_text = val
            elif "عدد العروض" in label:
                bids_count = parse_arabic_bids_count(val)

        skills = [
            el.get_text(" ", strip=True)
            for el in soup.select(CSS_SELECTORS["detail_skills"])
            if el.get_text(" ", strip=True)
        ]

        b_min, b_max = parse_budget_range(budget_text)
        result: dict[str, Any] = {
            "full_description": full_description,
            "budget_text": budget_text,
            "budget_min": b_min,
            "budget_max": b_max,
            "duration_text": duration_text,
            "skills": skills,
        }
        if bids_count is not None:
            result["bids_count"] = bids_count
        return result

    def fetch_project_details(self, project_url: str) -> dict[str, Any]:
        html_text = self.fetch_html(project_url)
        return self.parse_detail_html(html_text)
