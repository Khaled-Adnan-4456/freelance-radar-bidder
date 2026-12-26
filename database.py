"""
إدارة قاعدة بيانات SQLite لتطبيق "الراصد والمُقدِّم الذكي".
الجداول:
  - projects: تخزين الفرص بدون تكرار عبر project_url (UNIQUE).
  - submissions: سجل التقديمات لمنع التقديم المزدوج ومتابعة الحالة.
  - proposal_drafts: مسودات العروض المولدة والمعدلة قبل التقديم.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from config import DB_PATH


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Database:
    """طبقة الوصول إلى قاعدة بيانات SQLite بطريقة آمنة ومتوافقة مع Streamlit."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        """إنشاء الجداول والفهارس إن لم تكن موجودة."""
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL,
                    title TEXT NOT NULL,
                    project_url TEXT NOT NULL UNIQUE,
                    brief TEXT DEFAULT '',
                    full_description TEXT DEFAULT '',
                    budget_text TEXT DEFAULT '',
                    budget_min REAL,
                    budget_max REAL,
                    duration_text TEXT DEFAULT '',
                    bids_count INTEGER DEFAULT 0,
                    published_at_text TEXT DEFAULT '',
                    published_at_utc TEXT DEFAULT '',
                    client_name TEXT DEFAULT '',
                    skills_json TEXT DEFAULT '[]',
                    domain TEXT DEFAULT 'other',
                    keyword_score INTEGER DEFAULT 0,
                    match_score INTEGER DEFAULT 0,
                    match_reason TEXT DEFAULT '',
                    is_too_complex INTEGER DEFAULT 0,
                    notified_telegram INTEGER DEFAULT 0,
                    scraped_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_projects_platform ON projects(platform);
                CREATE INDEX IF NOT EXISTS idx_projects_score ON projects(match_score DESC);
                CREATE INDEX IF NOT EXISTS idx_projects_scraped ON projects(scraped_at DESC);

                CREATE TABLE IF NOT EXISTS submissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER,
                    project_url TEXT NOT NULL,
                    project_title TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    proposal_text TEXT NOT NULL,
                    price REAL NOT NULL,
                    duration_days INTEGER NOT NULL,
                    portfolio_link TEXT DEFAULT '',
                    mode TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_reason TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL
                );

                CREATE INDEX IF NOT EXISTS idx_submissions_url ON submissions(project_url);
                CREATE INDEX IF NOT EXISTS idx_submissions_created ON submissions(created_at DESC);

                CREATE TABLE IF NOT EXISTS proposal_drafts (
                    project_url TEXT PRIMARY KEY,
                    proposal_text TEXT DEFAULT '',
                    price REAL DEFAULT 50,
                    duration_days INTEGER DEFAULT 5,
                    portfolio_link TEXT DEFAULT '',
                    portfolio_title TEXT DEFAULT '',
                    ai_notes TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                """
            )

    # -------------------------------------------------------------------------
    # إدارة الفرص (projects)
    # -------------------------------------------------------------------------
    def upsert_project(self, project: dict[str, Any]) -> tuple[int, bool]:
        """
        حفظ مشروع جديد أو تحديث إحصاءات مشروع قائم بدون تكرار (حسب project_url).
        يُرجع: (project_id, is_new).
        """
        now = utc_now_iso()
        skills_val = project.get("skills", [])
        skills_json = (
            skills_val
            if isinstance(skills_val, str)
            else json.dumps(skills_val, ensure_ascii=False)
        )

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT id, full_description, budget_text, budget_min, budget_max, "
                "duration_text, skills_json, match_score, match_reason FROM projects WHERE project_url = ?",
                (project["project_url"],),
            ).fetchone()

            if existing is None:
                cur = conn.execute(
                    """
                    INSERT INTO projects (
                        platform, title, project_url, brief, full_description,
                        budget_text, budget_min, budget_max, duration_text,
                        bids_count, published_at_text, published_at_utc,
                        client_name, skills_json, domain, keyword_score,
                        match_score, match_reason, is_too_complex,
                        notified_telegram, scraped_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project["platform"],
                        project["title"],
                        project["project_url"],
                        project.get("brief", ""),
                        project.get("full_description", ""),
                        project.get("budget_text", ""),
                        project.get("budget_min"),
                        project.get("budget_max"),
                        project.get("duration_text", ""),
                        int(project.get("bids_count", 0) or 0),
                        project.get("published_at_text", ""),
                        project.get("published_at_utc", ""),
                        project.get("client_name", ""),
                        skills_json,
                        project.get("domain", "other"),
                        int(project.get("keyword_score", 0) or 0),
                        int(project.get("match_score", 0) or 0),
                        project.get("match_reason", ""),
                        int(bool(project.get("is_too_complex", False))),
                        int(bool(project.get("notified_telegram", False))),
                        now,
                        now,
                    ),
                )
                return int(cur.lastrowid), True

            # تحديث الحقول المتغيرة (مثل عدد العروض ووقت النشر وأي تفاصيل إضافية جديدة)
            new_full_desc = project.get("full_description") or existing["full_description"]
            new_budget_text = project.get("budget_text") or existing["budget_text"]
            new_budget_min = (
                project.get("budget_min")
                if project.get("budget_min") is not None
                else existing["budget_min"]
            )
            new_budget_max = (
                project.get("budget_max")
                if project.get("budget_max") is not None
                else existing["budget_max"]
            )
            new_duration = project.get("duration_text") or existing["duration_text"]
            new_skills = skills_json if skills_json != "[]" else existing["skills_json"]

            conn.execute(
                """
                UPDATE projects
                SET title = ?,
                    brief = COALESCE(NULLIF(?, ''), brief),
                    full_description = ?,
                    budget_text = ?,
                    budget_min = ?,
                    budget_max = ?,
                    duration_text = ?,
                    bids_count = ?,
                    published_at_text = COALESCE(NULLIF(?, ''), published_at_text),
                    published_at_utc = COALESCE(NULLIF(?, ''), published_at_utc),
                    client_name = COALESCE(NULLIF(?, ''), client_name),
                    skills_json = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    project["title"],
                    project.get("brief", ""),
                    new_full_desc,
                    new_budget_text,
                    new_budget_min,
                    new_budget_max,
                    new_duration,
                    int(project.get("bids_count", 0) or 0),
                    project.get("published_at_text", ""),
                    project.get("published_at_utc", ""),
                    project.get("client_name", ""),
                    new_skills,
                    now,
                    existing["id"],
                ),
            )
            return int(existing["id"]), False

    def update_project_evaluation(
        self,
        project_url: str,
        *,
        domain: str,
        keyword_score: int,
        match_score: int,
        match_reason: str,
        is_too_complex: bool,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE projects
                SET domain = ?,
                    keyword_score = ?,
                    match_score = ?,
                    match_reason = ?,
                    is_too_complex = ?,
                    updated_at = ?
                WHERE project_url = ?
                """,
                (
                    domain,
                    int(keyword_score),
                    int(match_score),
                    match_reason,
                    int(bool(is_too_complex)),
                    utc_now_iso(),
                    project_url,
                ),
            )

    def update_project_details(
        self,
        project_url: str,
        *,
        full_description: str = "",
        budget_text: str = "",
        budget_min: float | None = None,
        budget_max: float | None = None,
        duration_text: str = "",
        skills: list[str] | None = None,
    ) -> None:
        with self._connect() as conn:
            skills_json = json.dumps(skills, ensure_ascii=False) if skills is not None else None
            conn.execute(
                """
                UPDATE projects
                SET full_description = COALESCE(NULLIF(?, ''), full_description),
                    budget_text = COALESCE(NULLIF(?, ''), budget_text),
                    budget_min = COALESCE(?, budget_min),
                    budget_max = COALESCE(?, budget_max),
                    duration_text = COALESCE(NULLIF(?, ''), duration_text),
                    skills_json = COALESCE(?, skills_json),
                    updated_at = ?
                WHERE project_url = ?
                """,
                (
                    full_description,
                    budget_text,
                    budget_min,
                    budget_max,
                    duration_text,
                    skills_json,
                    utc_now_iso(),
                    project_url,
                ),
            )

    def mark_telegram_notified(self, project_url: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE projects SET notified_telegram = 1, updated_at = ? WHERE project_url = ?",
                (utc_now_iso(), project_url),
            )

    def get_projects(
        self,
        *,
        platforms: list[str] | None = None,
        domains: list[str] | None = None,
        max_bids: int | None = None,
        min_score: int = 0,
        search_query: str = "",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """استرجاع المشاريع مع الفلاتر وحالة التقديم السابقة."""
        clauses = ["p.match_score >= ?"]
        params: list[Any] = [int(min_score)]

        if platforms:
            placeholders = ",".join("?" for _ in platforms)
            clauses.append(f"p.platform IN ({placeholders})")
            params.extend(platforms)

        if domains:
            placeholders = ",".join("?" for _ in domains)
            clauses.append(f"p.domain IN ({placeholders})")
            params.extend(domains)

        if max_bids is not None:
            clauses.append("p.bids_count <= ?")
            params.append(int(max_bids))

        if search_query.strip():
            like = f"%{search_query.strip()}%"
            clauses.append("(p.title LIKE ? OR p.brief LIKE ? OR p.match_reason LIKE ?)")
            params.extend([like, like, like])

        where_sql = " AND ".join(clauses)
        query = f"""
            SELECT p.*,
                   (
                       SELECT s.status FROM submissions s
                       WHERE s.project_url = p.project_url
                       ORDER BY s.created_at DESC
                       LIMIT 1
                   ) AS latest_submission_status
            FROM projects p
            WHERE {where_sql}
            ORDER BY p.match_score DESC, p.published_at_utc DESC, p.scraped_at DESC
            LIMIT ?
        """
        params.append(int(limit))

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                try:
                    item["skills"] = json.loads(item.get("skills_json") or "[]")
                except json.JSONDecodeError:
                    item["skills"] = []
                results.append(item)
            return results

    def get_projects_by_urls(self, urls: list[str]) -> list[dict[str, Any]]:
        if not urls:
            return []
        placeholders = ",".join("?" for _ in urls)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM projects WHERE project_url IN ({placeholders})",
                urls,
            ).fetchall()
            by_url = {}
            for r in rows:
                item = dict(r)
                try:
                    item["skills"] = json.loads(item.get("skills_json") or "[]")
                except json.JSONDecodeError:
                    item["skills"] = []
                by_url[item["project_url"]] = item
            return [by_url[u] for u in urls if u in by_url]

    def get_project_by_url(self, project_url: str) -> dict[str, Any] | None:
        rows = self.get_projects_by_urls([project_url])
        return rows[0] if rows else None

    # -------------------------------------------------------------------------
    # إدارة سجل التقديمات ومنع التقديم المزدوج (submissions)
    # -------------------------------------------------------------------------
    def is_already_submitted(self, project_url: str) -> tuple[bool, str | None]:
        """
        التحقق من عدم التقديم المسبق على نفس الرابط.
        تعتبر الحالتان 'submitted' و 'filled' تقديمات مسجلة لمنع التكرار.
        """
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT status FROM submissions
                WHERE project_url = ? AND status IN ('submitted', 'filled')
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (project_url,),
            ).fetchone()
            if row:
                return True, str(row["status"])
            return False, None

    def record_submission(
        self,
        *,
        project_url: str,
        project_title: str,
        platform: str,
        proposal_text: str,
        price: float,
        duration_days: int,
        portfolio_link: str,
        mode: str,
        status: str,
        error_reason: str = "",
        project_id: int | None = None,
    ) -> int:
        now = utc_now_iso()
        with self._connect() as conn:
            if project_id is None:
                p_row = conn.execute(
                    "SELECT id FROM projects WHERE project_url = ?",
                    (project_url,),
                ).fetchone()
                project_id = int(p_row["id"]) if p_row else None

            cur = conn.execute(
                """
                INSERT INTO submissions (
                    project_id, project_url, project_title, platform,
                    proposal_text, price, duration_days, portfolio_link,
                    mode, status, error_reason, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    project_url,
                    project_title,
                    platform,
                    proposal_text,
                    float(price),
                    int(duration_days),
                    portfolio_link,
                    mode,
                    status,
                    error_reason,
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def get_submissions(
        self,
        *,
        platform: str | None = None,
        status: str | None = None,
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        params: list[Any] = []
        if platform and platform != "all":
            clauses.append("platform = ?")
            params.append(platform)
        if status and status != "all":
            clauses.append("status = ?")
            params.append(status)

        query = f"""
            SELECT * FROM submissions
            WHERE {' AND '.join(clauses)}
            ORDER BY created_at DESC
            LIMIT ?
        """
        params.append(int(limit))
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(query, params).fetchall()]

    # -------------------------------------------------------------------------
    # مسودات العروض (proposal_drafts)
    # -------------------------------------------------------------------------
    def save_draft(
        self,
        *,
        project_url: str,
        proposal_text: str,
        price: float,
        duration_days: int,
        portfolio_link: str = "",
        portfolio_title: str = "",
        ai_notes: str = "",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO proposal_drafts (
                    project_url, proposal_text, price, duration_days,
                    portfolio_link, portfolio_title, ai_notes, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(project_url) DO UPDATE SET
                    proposal_text = excluded.proposal_text,
                    price = excluded.price,
                    duration_days = excluded.duration_days,
                    portfolio_link = excluded.portfolio_link,
                    portfolio_title = excluded.portfolio_title,
                    ai_notes = excluded.ai_notes,
                    updated_at = excluded.updated_at
                """,
                (
                    project_url,
                    proposal_text,
                    float(price),
                    int(duration_days),
                    portfolio_link,
                    portfolio_title,
                    ai_notes,
                    utc_now_iso(),
                ),
            )

    def get_draft(self, project_url: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM proposal_drafts WHERE project_url = ?",
                (project_url,),
            ).fetchone()
            return dict(row) if row else None

    def delete_draft(self, project_url: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM proposal_drafts WHERE project_url = ?",
                (project_url,),
            )

    def get_stats(self) -> dict[str, int]:
        with self._connect() as conn:
            total_projects = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
            high_match = conn.execute(
                "SELECT COUNT(*) FROM projects WHERE match_score >= 80"
            ).fetchone()[0]
            total_submitted = conn.execute(
                "SELECT COUNT(*) FROM submissions WHERE status = 'submitted'"
            ).fetchone()[0]
            total_filled = conn.execute(
                "SELECT COUNT(*) FROM submissions WHERE status = 'filled'"
            ).fetchone()[0]
            total_failed = conn.execute(
                "SELECT COUNT(*) FROM submissions WHERE status = 'failed'"
            ).fetchone()[0]
            return {
                "total_projects": int(total_projects),
                "high_match": int(high_match),
                "total_submitted": int(total_submitted),
                "total_filled": int(total_filled),
                "total_failed": int(total_failed),
            }
