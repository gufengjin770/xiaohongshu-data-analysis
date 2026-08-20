from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .hotboard_service import DB_PATH, store as hotboard_store
from .idea_service import ContentIdeaStore, ideas, now_iso


class ContentProjectStore:
    def __init__(self, path: Path = DB_PATH, idea_store: ContentIdeaStore = ideas) -> None:
        self.path = path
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
                CREATE TABLE IF NOT EXISTS content_projects (
                    id TEXT PRIMARY KEY,
                    idea_id TEXT NOT NULL REFERENCES content_ideas(id) ON DELETE CASCADE,
                    account_id TEXT,
                    platform TEXT NOT NULL DEFAULT 'xiaohongshu',
                    title TEXT NOT NULL DEFAULT '',
                    body TEXT NOT NULL DEFAULT '',
                    cover_headline TEXT NOT NULL DEFAULT '',
                    cover_subheadline TEXT NOT NULL DEFAULT '',
                    cover_note TEXT NOT NULL DEFAULT '',
                    hashtags_json TEXT NOT NULL DEFAULT '[]',
                    title_style TEXT NOT NULL DEFAULT '真实体验',
                    status TEXT NOT NULL DEFAULT 'draft',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(idea_id, platform)
                );
                CREATE TABLE IF NOT EXISTS ai_generation_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content_project_id TEXT NOT NULL REFERENCES content_projects(id) ON DELETE CASCADE,
                    generation_type TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    error TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_content_projects_updated ON content_projects(updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_ai_generation_project ON ai_generation_runs(content_project_id, id DESC);
                """
            )

    def _serialize(self, row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        result = dict(row)
        result["hashtags"] = json.loads(result.pop("hashtags_json"))
        result["idea"] = self.idea_store.get(result["idea_id"])
        topic_id = (result["idea"] or {}).get("source_topic_id")
        analysis = hotboard_store.get_analysis(topic_id) if topic_id else None
        notes = sorted((analysis or {}).get("notes") or [], key=lambda item: item.get("interaction_count") or item.get("like_count") or 0, reverse=True)[:5]
        result["reference_samples"] = [
            {"title": note.get("title"), "like_count": note.get("like_count"), "collect_count": note.get("collect_count"), "comment_count": note.get("comment_count")}
            for note in notes
        ]
        result["content_completeness"] = round(sum(bool(result[key].strip()) if isinstance(result[key], str) else bool(result[key]) for key in ("title", "body", "cover_headline", "hashtags")) / 4, 2)
        with self.connect() as db:
            has_publications = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='publications'").fetchone()
            publication = db.execute(
                "SELECT id,published_url,canonical_url,published_at,status,last_collected_at FROM publications WHERE content_project_id=? AND platform='xiaohongshu'",
                (result["id"],),
            ).fetchone() if has_publications else None
        result["publication"] = dict(publication) if publication else None
        return result

    def get(self, project_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM content_projects WHERE id=?", (project_id,)).fetchone()
        return self._serialize(row) if row else None

    def get_by_idea(self, idea_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM content_projects WHERE idea_id=? AND platform='xiaohongshu'", (idea_id,)).fetchone()
        return self._serialize(row) if row else None

    def list(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM content_projects ORDER BY updated_at DESC").fetchall()
        return [self._serialize(row) for row in rows]

    def get_or_create_from_idea(self, idea_id: str) -> tuple[dict[str, Any], bool]:
        existing = self.get_by_idea(idea_id)
        if existing:
            return existing, False
        idea = self.idea_store.get(idea_id)
        if not idea:
            raise LookupError("未找到该选题")
        timestamp = now_iso()
        project_id = uuid.uuid4().hex
        try:
            with self.connect() as db:
                db.execute(
                    """INSERT INTO content_projects(id,idea_id,account_id,platform,title,title_style,status,created_at,updated_at)
                       VALUES(?,?,?,'xiaohongshu',?,'真实体验','draft',?,?)""",
                    (project_id, idea_id, idea.get("account_id"), idea.get("title") or "", timestamp, timestamp),
                )
                if idea.get("status") in {"idea", "planned"}:
                    db.execute("UPDATE content_ideas SET status='creating',updated_at=? WHERE id=?", (timestamp, idea_id))
        except sqlite3.IntegrityError:
            existing = self.get_by_idea(idea_id)
            if existing:
                return existing, False
            raise
        return self.get(project_id) or {}, True

    def update(self, project_id: str, changes: dict[str, Any]) -> dict[str, Any] | None:
        current = self.get(project_id)
        if not current:
            return None
        changes = dict(changes)
        if changes.get("status") == "ready":
            title = changes.get("title", current["title"])
            body = changes.get("body", current["body"])
            if not str(title).strip() or not str(body).strip():
                raise ValueError("标题和正文填写后才能标记为待发布")
        aliases = {"hashtags": "hashtags_json"}
        writable: dict[str, Any] = {}
        for key, value in changes.items():
            writable[aliases.get(key, key)] = json.dumps(value, ensure_ascii=False) if key == "hashtags" else value
        content_fields = {"title", "body", "cover_headline", "cover_subheadline", "cover_note", "hashtags_json"}
        if "status" not in writable and any(key in writable for key in content_fields) and current["status"] == "draft":
            writable["status"] = "editing"
        timestamp = now_iso()
        writable["updated_at"] = timestamp
        with self.connect() as db:
            db.execute(f"UPDATE content_projects SET {','.join(f'{key}=?' for key in writable)} WHERE id=?", [*writable.values(), project_id])
            project_status = str(writable.get("status") or current["status"])
            if project_status == "ready":
                db.execute("UPDATE content_ideas SET status='ready',updated_at=? WHERE id=?", (timestamp, current["idea_id"]))
            elif project_status == "published":
                db.execute("UPDATE content_ideas SET status='published',updated_at=? WHERE id=?", (timestamp, current["idea_id"]))
            elif project_status in {"draft", "editing"}:
                db.execute("UPDATE content_ideas SET status='creating',updated_at=? WHERE id=? AND status IN ('idea','planned','creating','ready')", (timestamp, current["idea_id"]))
        return self.get(project_id)

    def record_generation(self, project_id: str, generation_type: str, provider: str, model: str, *, success: bool, error: str | None = None) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT INTO ai_generation_runs(content_project_id,generation_type,provider,model,created_at,success,error) VALUES(?,?,?,?,?,?,?)",
                (project_id, generation_type, provider, model, now_iso(), int(success), (error or "")[:500] or None),
            )


projects = ContentProjectStore()
