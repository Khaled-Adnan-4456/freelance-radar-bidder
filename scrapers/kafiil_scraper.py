"""
راصد منصة كفيل (Kafiil Scraper).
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
    parse_budget_range,
    parse_datetime_or_relative,
)

# =============================================================================
# محددات CSS لمنصة كفيل (مفصولة هنا لسهولة الصيانة)
# =============================================================================
CSS_SELECTORS: dict[str, str] = {
    # صفحة قائمة المشاريع (https://kafiil.com/projects)
    "project_card": "#projects div.project-box, div.project-box",
    "title_link": "a.name[href*='/project/'], a[href*='/project/']",
    "title_tag_badge": "span.tag",
    "client_link": ".down a.user, a.user",
    "time_icon": ".down i.fa-clock, i.fa-clock",
    "bids_icon": ".down i.fa-hand-holding-usd, i.fa-hand-holding-usd",
    "budget": ".left p.price, p.price",
    "brief": "p.info-content",
    # صفحة تفاصيل المشروع
    "detail_description": ".project-details .info-content, .project-description, .description-box, .info-content",
    "detail_skills": ".skills a, .tags a, .project-skills span",
    "detail_duration": ".delivery-time, .project-duration",
}

KAFIIL_BASE_URL = "https://kafiil.com"
KAFIIL_PROJECTS_URL = "https://kafiil.com/projects"


class KafiilScraper(BaseScraper):
    platform_key = "kafiil"
    platform_name_ar = "كفيل"

    def parse_listing_html(self, html_text: str) -> list[ScrapedProject]:
        """تحليل صفحة قائمة المشاريع في كفيل."""
        soup = make_soup(html_text)
        cards = soup.select(CSS_SELECTORS["project_card"])
        projects: list[ScrapedProject] = []

        for card in cards:
            link_el = card.select_one(CSS_SELECTORS["title_link"])
            if not link_el or not link_el.get("href"):
                continue

            project_url = urljoin(KAFIIL_BASE_URL, link_el["href"].strip()).split("?")[0]

            # استخراج العنوان بدون شارة الحالة مثل "مفتوح"
            link_copy = make_soup(str(link_el))
            for badge in link_copy.select(CSS_SELECTORS["title_tag_badge"]):
                badge.decompose()
            title = link_copy.get_text(" ", strip=True)
            if not title or not project_url:
                continue

            # الوصف المختصر
            brief_el = card.select_one(CSS_SELECTORS["brief"])
            brief = brief_el.get_text(" ", strip=True) if brief_el else ""

            # الميزانية
            budget_el = card.select_one(CSS_SELECTORS["budget"])
            budget_text = budget_el.get_text(" ", strip=True) if budget_el else ""
            b_min, b_max = parse_budget_range(budget_text)

            # صاحب المشروع
            client_el = card.select_one(CSS_SELECTORS["client_link"])
            client_name = client_el.get_text(" ", strip=True) if client_el else ""

            # وقت النشر
            pub_text = ""
            t_icon = card.select_one(CSS_SELECTORS["time_icon"])
            if t_icon and t_icon.parent:
                pub_text = t_icon.parent.get_text(" ", strip=True)
            pub_utc = parse_datetime_or_relative(pub_text)

            # عدد العروض
            bids_count = 0
            b_icon = card.select_one(CSS_SELECTORS["bids_icon"])
            if b_icon and b_icon.parent:
                bids_count = parse_arabic_bids_count(b_icon.parent.get_text(" ", strip=True))

            projects.append(
                ScrapedProject(
                    platform=self.platform_key,
                    title=title,
                    project_url=project_url,
                    brief=brief,
                    budget_text=budget_text,
                    budget_min=b_min,
                    budget_max=b_max,
                    bids_count=bids_count,
                    published_at_text=pub_text,
                    published_at_utc=pub_utc,
                    client_name=client_name,
                )
            )

        return projects

    def scrape_projects(self, max_pages: int = 2) -> list[ScrapedProject]:
        """جلب أحدث المشاريع المفتوحة من كفيل."""
        all_projects: list[ScrapedProject] = []
        seen_urls: set[str] = set()

        for page in range(1, max(1, max_pages) + 1):
            url = KAFIIL_PROJECTS_URL if page == 1 else f"{KAFIIL_PROJECTS_URL}?page={page}"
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
        """تحليل صفحة تفاصيل مشروع في كفيل."""
        soup = make_soup(html_text)
        desc_el = soup.select_one(CSS_SELECTORS["detail_description"])
        full_description = desc_el.get_text("\n", strip=True) if desc_el else ""

        if not full_description:
            meta_desc = soup.find("meta", attrs={"name": "description"})
            if meta_desc and meta_desc.get("content"):
                full_description = str(meta_desc["content"]).strip()

        dur_el = soup.select_one(CSS_SELECTORS["detail_duration"])
        duration_text = dur_el.get_text(" ", strip=True) if dur_el else ""

        skills = [
            el.get_text(" ", strip=True)
            for el in soup.select(CSS_SELECTORS["detail_skills"])
            if el.get_text(" ", strip=True) and len(el.get_text(" ", strip=True)) <= 40
        ][:12]

        return {
            "full_description": full_description,
            "duration_text": duration_text,
            "skills": skills,
        }

    def fetch_project_details(self, project_url: str) -> dict[str, Any]:
        html_text = self.fetch_html(project_url)
        return self.parse_detail_html(html_text)
