from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from utils import canonicalize_url, extract_note_id

from .content_service import ContentProjectStore, projects
from .hotboard_service import DB_PATH
from .idea_service import ContentIdeaStore, ideas, now_iso


class PublicationStore:
    def __init__(
        self, path: Path = DB_PATH, project_store: ContentProjectStore = projects,
        idea_store: ContentIdeaStore = ideas,
    ) -> None:
        self.path = path
        self.project_store = project_store
        self.idea_store = idea_store
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=20)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _init_db(self) -> None:
        with self.connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS publications (
                    id TEXT PRIMARY KEY,
                    content_project_id TEXT NOT NULL REFERENCES content_projects(id) ON DELETE CASCADE,
                    idea_id TEXT NOT NULL REFERENCES content_ideas(id) ON DELETE CASCADE,
                    account_id TEXT,
                    platform TEXT NOT NULL DEFAULT 'xiaohongshu',
                    published_url TEXT NOT NULL,
                    canonical_url TEXT NOT NULL,
                    platform_note_id TEXT,
                    published_at TEXT NOT NULL,
                    notes TEXT,
                    status TEXT NOT NULL DEFAULT 'published',
                    first_collected_at TEXT,
                    last_collected_at TEXT,
                    last_collection_error TEXT,
                    observed_title TEXT,
                    observed_description TEXT,
                    observed_hashtags_json TEXT,
                    observed_publish_display TEXT,
                    observed_content_type TEXT,
                    hotspot_on_board_at_publish INTEGER,
                    hotspot_rank_at_publish INTEGER,
                    hotspot_value_at_publish TEXT,
                    hotspot_trend_at_publish TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(content_project_id, platform)
                );
                CREATE INDEX IF NOT EXISTS idx_publications_updated ON publications(updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_publications_account ON publications(account_id, published_at DESC);
                """
            )
            columns = {row["name"] for row in db.execute("PRAGMA table_info(publications)")}
            migrations = {
                "hotspot_on_board_at_publish": "INTEGER", "hotspot_rank_at_publish": "INTEGER",
                "hotspot_value_at_publish": "TEXT", "hotspot_trend_at_publish": "TEXT",
            }
            for name, column_type in migrations.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE publications ADD COLUMN {name} {column_type}")

    @staticmethod
    def _decode(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        result = dict(row)
        result["observed_hashtags"] = json.loads(result.pop("observed_hashtags_json") or "[]")
        return result

    def _serialize(self, row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        result = self._decode(row)
        result["project"] = self.project_store.get(result["content_project_id"])
        result["idea"] = self.idea_store.get(result["idea_id"])
        with self.connect() as db:
            has_snapshots = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metric_snapshots'").fetchone()
            has_reviews = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='content_reviews'").fetchone()
            latest = db.execute("SELECT * FROM metric_snapshots WHERE publication_id=? ORDER BY collected_at DESC,id DESC LIMIT 1", (result["id"],)).fetchone() if has_snapshots else None
            review = db.execute("SELECT id,review_type,replicate_score,replicate_level,review_completeness,created_at,updated_at FROM content_reviews WHERE publication_id=? AND review_type='rule' ORDER BY created_at DESC,id DESC LIMIT 1", (result["id"],)).fetchone() if has_reviews else None
            snapshot_count = db.execute("SELECT COUNT(*) AS count FROM metric_snapshots WHERE publication_id=?", (result["id"],)).fetchone()["count"] if has_snapshots else 0
        result["latest_snapshot"] = dict(latest) if latest else None
        result["snapshot_count"] = int(snapshot_count)
        result["rule_review"] = dict(review) if review else None
        result["review_status"] = "reviewed" if review and latest and review["updated_at"] >= latest["created_at"] else "pending" if latest else "uncollected"
        return result

    def get(self, publication_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM publications WHERE id=?", (publication_id,)).fetchone()
        return self._serialize(row) if row else None

    def get_by_project(self, project_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM publications WHERE content_project_id=? AND platform='xiaohongshu'", (project_id,)).fetchone()
        return self._serialize(row) if row else None

    def list(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM publications WHERE status!='archived' ORDER BY published_at DESC,created_at DESC").fetchall()
        return [self._serialize(row) for row in rows]

    def create(self, content_project_id: str, published_url: str, published_at: str, notes: str | None = None) -> tuple[dict[str, Any], bool]:
        project = self.project_store.get(content_project_id)
        if not project:
            raise LookupError("未找到该内容项目")
        if project["status"] not in {"ready", "published"}:
            raise ValueError("内容需先标记为待发布，才能登记发布结果")
        existing = self.get_by_project(content_project_id)
        if existing:
            return existing, False
        timestamp = now_iso()
        publication_id = uuid.uuid4().hex
        canonical = canonicalize_url(published_url)
        hotspot = (project.get("idea") or {}).get("current_hotspot") or {}
        with self.connect() as db:
            try:
                db.execute(
                    """INSERT INTO publications(
                        id,content_project_id,idea_id,account_id,platform,published_url,canonical_url,
                        platform_note_id,published_at,notes,status,hotspot_on_board_at_publish,hotspot_rank_at_publish,
                        hotspot_value_at_publish,hotspot_trend_at_publish,created_at,updated_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,'published',?,?,?,?,?,?)""",
                    (
                        publication_id, content_project_id, project["idea_id"], project.get("account_id"),
                        "xiaohongshu", published_url, canonical, extract_note_id(canonical), published_at,
                        notes, int(bool(hotspot.get("on_board"))) if hotspot else None, hotspot.get("rank"),
                        hotspot.get("hot_value"), hotspot.get("trend"), timestamp, timestamp,
                    ),
                )
                db.execute("UPDATE content_projects SET status='published',updated_at=? WHERE id=?", (timestamp, content_project_id))
                db.execute("UPDATE content_ideas SET status='published',updated_at=? WHERE id=?", (timestamp, project["idea_id"]))
            except sqlite3.IntegrityError:
                existing = self.get_by_project(content_project_id)
                if existing:
                    return existing, False
                raise
        return self.get(publication_id) or {}, True

    def mark_collecting(self, publication_id: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE publications SET status='collecting',last_collection_error=NULL,updated_at=? WHERE id=?", (now_iso(), publication_id))

    def mark_collection_failed(self, publication_id: str, error: str) -> None:
        with self.connect() as db:
            db.execute(
                "UPDATE publications SET status='collection_failed',last_collection_error=?,updated_at=? WHERE id=?",
                (error[:500], now_iso(), publication_id),
            )

    def mark_collected(self, publication_id: str, collected_at: str, observed: dict[str, Any] | None = None) -> None:
        observed = observed or {}
        with self.connect() as db:
            db.execute(
                """UPDATE publications SET status='collected',
                   first_collected_at=COALESCE(first_collected_at,?),last_collected_at=?,last_collection_error=NULL,
                   observed_title=COALESCE(?,observed_title),observed_description=COALESCE(?,observed_description),
                   observed_hashtags_json=COALESCE(?,observed_hashtags_json),observed_publish_display=COALESCE(?,observed_publish_display),
                   observed_content_type=COALESCE(?,observed_content_type),updated_at=? WHERE id=?""",
                (
                    collected_at, collected_at, observed.get("title"), observed.get("description"),
                    json.dumps(observed.get("hashtags") or [], ensure_ascii=False) if "hashtags" in observed else None, observed.get("publish_display"),
                    observed.get("content_type"), now_iso(), publication_id,
                ),
            )


publications = PublicationStore()
