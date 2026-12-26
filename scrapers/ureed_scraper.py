"""
راصد منصة أريد (Ureed Scraper — https://app.ureed.com/find-projects).
تعمل منصة أريد كتطبيق ويب تفاعلي (SPA)، لذا تعتمد على Playwright مع جلسة
browser_profile/ لجلب المشاريع المعروضة بأمان ودون محاولة تجاوز أي تحقق.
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
# محددات CSS لمنصة أريد (مفصولة هنا لسهولة الصيانة)
# =============================================================================
CSS_SELECTORS: dict[str, str] = {
    # صفحة تصفح المشاريع في تطبيق أريد (https://app.ureed.com/find-projects)
    "project_card": "[class*='project-card'], [class*='ProjectCard'], [class*='job-card'], article, [data-testid*='project']",
    "project_link": "a[href*='/project/'], a[href*='/projects/'], a[href*='/job/']",
    "title": "h2, h3, h4, a[href*='/project']",
    "brief": "p, [class*='description']",
    "skills": "[class*='skill'], [class*='tag'], [class*='chip']",
    # صفحة تفاصيل المشروع
    "detail_description": "[class*='description'], main p, article",
}

UREED_APP_BASE = "https://app.ureed.com"
UREED_PROJECTS_URL = "https://app.ureed.com/find-projects"


def _is_valid_ureed_project_href(href: str) -> bool:
    if not href:
        return False
    lower = href.lower()
    if any(bad in lower for bad in ("find-projects", "create", "new", "login", "register")):
        return False
    return any(tok in lower for tok in ("/project/", "/projects/", "/job/"))


class UreedScraper(BaseScraper):
    platform_key = "ureed"
    platform_name_ar = "أريد"

    def _extract_card_data(self, card, seen_urls: set[str]) -> ScrapedProject | None:
        link_el = None
        for a in card.select(CSS_SELECTORS["project_link"]):
            href = str(a.get("href") or "").strip()
            if _is_valid_ureed_project_href(href):
                link_el = a
                break
        if not link_el:
            return None

        project_url = urljoin(UREED_APP_BASE, str(link_el["href"]).strip()).split("?")[0]
        if project_url in seen_urls:
            return None

        title_el = card.select_one("h2, h3, h4") or link_el
        title = title_el.get_text(" ", strip=True)
        if not title or len(title) < 4:
            title = link_el.get_text(" ", strip=True)
        if not title or len(title) < 4:
            return None

        paragraphs = [p.get_text(" ", strip=True) for p in card.select("p") if len(p.get_text(strip=True)) >= 20]
        brief = paragraphs[0] if paragraphs else ""
        full_text = card.get_text(" | ", strip=True)

        # الميزانية (USD / $)
        budget_text = ""
        b_match = re.search(
            r"(\$\s*\d[\d,\.]*(?:\s*-\s*\$?\s*\d[\d,\.]*)?|\d[\d,\.]*\s*(?:-|to|إلى)\s*\d[\d,\.]*\s*(?:USD|\$)|\d[\d,\.]*\s*USD)",
            full_text,
            re.IGNORECASE,
        )
        if b_match:
            budget_text = b_match.group(1).strip()
        b_min, b_max = parse_budget_range(budget_text)

        # عدد العروض (عربي أو إنجليزي)
        bids_count = 0
        bids_match = re.search(
            r"(\d+\s*(?:عرض|عروض|proposals?|bids?)|عرض واحد|عرضان)",
            full_text,
            re.IGNORECASE,
        )
        if bids_match:
            bids_count = parse_arabic_bids_count(bids_match.group(1))

        # وقت النشر
        pub_text = ""
        time_match = re.search(
            r"(منذ\s+[^|،\n]{2,25}|\d+\s*(?:minutes?|hours?|days?)\s+ago)",
            full_text,
            re.IGNORECASE,
        )
        if time_match:
            pub_text = time_match.group(1).strip()
        pub_utc = parse_datetime_or_relative(pub_text)

        skills = [
            el.get_text(" ", strip=True)
            for el in card.select(CSS_SELECTORS["skills"])
            if 2 <= len(el.get_text(strip=True)) <= 35
        ][:8]

        seen_urls.add(project_url)
        return ScrapedProject(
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
            skills=skills,
        )

    def parse_listing_html(self, html_text: str) -> list[ScrapedProject]:
        """تحليل HTML المصيّر لقائمة مشاريع أريد."""
        soup = make_soup(html_text)
        projects: list[ScrapedProject] = []
        seen_urls: set[str] = set()

        for card in soup.select(CSS_SELECTORS["project_card"]):
            item = self._extract_card_data(card, seen_urls)
            if item:
                projects.append(item)

        if not projects:
            for a in soup.select(CSS_SELECTORS["project_link"]):
                href = str(a.get("href") or "").strip()
                if not _is_valid_ureed_project_href(href):
                    continue
                container = a.find_parent(["article", "li", "section", "div"])
                if container:
                    item = self._extract_card_data(container, seen_urls)
                    if item:
                        projects.append(item)

        return projects

    def scrape_projects(self, max_pages: int = 1) -> list[ScrapedProject]:
        """جلب أحدث المشاريع من app.ureed.com/find-projects عبر Playwright."""
        rendered_html = self.fetch_html_with_playwright(
            UREED_PROJECTS_URL,
            wait_selector="a[href*='/project'], [class*='project']",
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
        return {
            "full_description": "\n".join(dict.fromkeys(paragraphs))[:3000],
            "skills": [],
        }

    def fetch_project_details(self, project_url: str) -> dict[str, Any]:
        rendered_html = self.fetch_html_with_playwright(project_url, wait_ms=3500)
        return self.parse_detail_html(rendered_html)
