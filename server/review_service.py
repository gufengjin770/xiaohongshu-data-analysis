from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from statistics import mean
from typing import Any, Iterator

from .hotboard_service import DB_PATH
from .idea_service import ContentIdeaStore, ideas, now_iso
from .metric_service import MetricSnapshotStore, snapshots
from .publication_service import PublicationStore, publications


METRICS = ("like_count", "collect_count", "comment_count", "share_count", "total_engagement")
LABELS = {
    "like_count": "点赞", "collect_count": "收藏", "comment_count": "评论",
    "share_count": "分享", "total_engagement": "总互动",
}
LEVELS = {5: "强烈值得复刻", 4: "值得复刻", 3: "可以继续观察", 2: "不优先", 1: "不建议直接复刻"}


def _stable_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _recent_notes(dashboard: dict[str, Any] | None, platform_note_id: str | None) -> list[dict[str, Any]]:
    notes = list((dashboard or {}).get("notes") or [])
    notes.sort(key=lambda item: item.get("publish_time") or "", reverse=True)
    # Current publication + up to nine previous notes forms a comparable recent-10 set.
    return [item for item in notes if not platform_note_id or item.get("note_id") != platform_note_id][:9]


def _note_metric(note: dict[str, Any], metric: str) -> int | float | None:
    if metric == "total_engagement":
        value = note.get("interaction_count")
        if isinstance(value, (int, float)):
            return value
        parts = [note.get(key) for key in METRICS[:4]]
        known = [value for value in parts if isinstance(value, (int, float))]
        return sum(known) if known else None
    value = note.get(metric)
    return value if isinstance(value, (int, float)) else None


def calculate_rule_review(publication: dict[str, Any], dashboard: dict[str, Any] | None) -> dict[str, Any]:
    snapshot = publication.get("latest_snapshot")
    if not snapshot:
        raise ValueError("至少保存一个数据快照后才能复盘")
    recent = _recent_notes(dashboard, publication.get("platform_note_id"))
    comparisons: dict[str, dict[str, Any]] = {}
    for metric in METRICS:
        current = snapshot.get(metric)
        values = [value for note in recent if isinstance((value := _note_metric(note, metric)), (int, float))]
        average = round(mean(values), 2) if values else None
        rank = 1 + sum(value > current for value in values) if isinstance(current, (int, float)) and values else None
        delta = round((current - average) / average * 100, 1) if isinstance(current, (int, float)) and average not in (None, 0) else None
        comparisons[metric] = {
            "current": current, "recent_average": average, "delta_percent": delta,
            "rank": rank, "sample_size": len(values) + (1 if isinstance(current, (int, float)) else 0),
            "baseline_size": len(values),
        }

    strengths: list[dict[str, str]] = []
    weaknesses: list[dict[str, str]] = []
    evidence: list[str] = []
    total = comparisons["total_engagement"]
    collect = comparisons["collect_count"]
    comment = comparisons["comment_count"]
    share = comparisons["share_count"]

    if total["rank"] is not None and total["rank"] <= 3:
        finding = "总互动进入近期 TOP3"
        proof = f"总互动在可比较的 {total['sample_size']} 篇中排名 #{total['rank']}"
        strengths.append({"finding": finding, "evidence": proof}); evidence.append(proof)
    if collect["delta_percent"] is not None and collect["delta_percent"] >= 50:
        finding = "收藏明显高于近期平均"
        proof = f"收藏 {collect['current']}，比近期平均 {collect['recent_average']:g} 高 {collect['delta_percent']:+g}%"
        strengths.append({"finding": finding, "evidence": proof}); evidence.append(proof)
    if comment["delta_percent"] is not None and comment["delta_percent"] <= -30:
        finding = "评论表现弱于近期平均"
        proof = f"评论 {comment['current']}，比近期平均 {comment['recent_average']:g} 低 {abs(comment['delta_percent']):g}%"
        weaknesses.append({"finding": finding, "evidence": proof}); evidence.append(proof)
    if share["rank"] is not None and share["rank"] <= 3:
        proof = f"分享在可比较的 {share['sample_size']} 篇中排名 #{share['rank']}"
        strengths.append({"finding": "分享表现进入近期 TOP3", "evidence": proof}); evidence.append(proof)
    if not strengths:
        evidence.append("当前已知指标尚未触发强表现规则")
    if not weaknesses:
        evidence.append("当前已知指标未触发明显弱项规则")

    score = 3
    if total["delta_percent"] is not None:
        score += 1 if total["delta_percent"] >= 20 else -1 if total["delta_percent"] <= -20 else 0
    if collect["delta_percent"] is not None and collect["delta_percent"] >= 50:
        score += 1
    if total["rank"] is not None and total["rank"] <= 3:
        score += 1
    if comment["delta_percent"] is not None and comment["delta_percent"] <= -30:
        score -= 1
    score = max(1, min(5, score))
    snapshot_completeness = float(snapshot.get("engagement_completeness") or 0)
    comparable = sum(item["recent_average"] is not None and item["current"] is not None for item in comparisons.values())
    review_completeness = round((snapshot_completeness + comparable / len(METRICS)) / 2, 2)
    project = publication.get("project") or {}
    idea = publication.get("idea") or {}
    next_title = f"{idea.get('title') or project.get('title') or '当前内容'}：下一篇延伸"
    next_actions = []
    if collect["delta_percent"] is not None and collect["delta_percent"] >= 50:
        next_actions.append("延续可保存、可照做的结构，并换一个更具体的使用场景。")
    if comment["delta_percent"] is not None and comment["delta_percent"] <= -30:
        next_actions.append("下一篇增加明确提问或选择题式互动，引导真实评论。")
    if not next_actions:
        next_actions.append("继续积累 3 天和 7 天快照后，再判断是否扩展为系列。")
    return {
        "replicate_score": score, "replicate_level": LEVELS[score],
        "review_completeness": review_completeness, "strengths": strengths, "weaknesses": weaknesses,
        "evidence": evidence, "comparisons": comparisons, "next_actions": next_actions,
        "next_idea": {"title": next_title, "angle": idea.get("angle") or "延续当前母题，替换为新的具体场景", "reason": LEVELS[score]},
        "baseline": {"account_nickname": idea.get("account_nickname"), "recent_note_count": len(recent)},
    }


class ReviewStore:
    def __init__(
        self, path: Path = DB_PATH, publication_store: PublicationStore = publications,
        snapshot_store: MetricSnapshotStore = snapshots, idea_store: ContentIdeaStore = ideas,
    ) -> None:
        self.path = path
        self.publication_store = publication_store
        self.snapshot_store = snapshot_store
        self.idea_store = idea_store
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
                CREATE TABLE IF NOT EXISTS content_reviews (
                    id TEXT PRIMARY KEY,
                    publication_id TEXT NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
                    review_type TEXT NOT NULL,
                    input_hash TEXT NOT NULL,
                    replicate_score INTEGER,
                    replicate_level TEXT,
                    review_completeness REAL NOT NULL,
                    summary TEXT,
                    strengths_json TEXT NOT NULL,
                    weaknesses_json TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    comparisons_json TEXT NOT NULL,
                    next_actions_json TEXT NOT NULL,
                    next_idea_json TEXT,
                    ai_provider TEXT,
                    ai_model TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(publication_id,review_type,input_hash)
                );
                CREATE INDEX IF NOT EXISTS idx_content_reviews_publication
                    ON content_reviews(publication_id,review_type,created_at DESC);
                """
            )

    @staticmethod
    def _serialize(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
        result = dict(row)
        for key in ("strengths", "weaknesses", "evidence", "comparisons", "next_actions", "next_idea"):
            value = result.pop(f"{key}_json")
            result[key] = json.loads(value) if value else None
        return result

    def get(self, review_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM content_reviews WHERE id=?", (review_id,)).fetchone()
        return self._serialize(row) if row else None

    def latest(self, publication_id: str, review_type: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM content_reviews WHERE publication_id=? AND review_type=? ORDER BY created_at DESC,id DESC LIMIT 1",
                (publication_id, review_type),
            ).fetchone()
        return self._serialize(row) if row else None

    def by_hash(self, publication_id: str, review_type: str, input_hash: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM content_reviews WHERE publication_id=? AND review_type=? AND input_hash=?",
                (publication_id, review_type, input_hash),
            ).fetchone()
        return self._serialize(row) if row else None

    def save(self, publication_id: str, review_type: str, input_hash: str, result: dict[str, Any], *, provider: str | None = None, model: str | None = None) -> dict[str, Any]:
        cached = self.by_hash(publication_id, review_type, input_hash)
        if cached:
            return cached
        review_id = uuid.uuid4().hex
        timestamp = now_iso()
        with self.connect() as db:
            db.execute(
                """INSERT INTO content_reviews(
                    id,publication_id,review_type,input_hash,replicate_score,replicate_level,review_completeness,
                    summary,strengths_json,weaknesses_json,evidence_json,comparisons_json,next_actions_json,
                    next_idea_json,ai_provider,ai_model,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    review_id, publication_id, review_type, input_hash, result.get("replicate_score"),
                    result.get("replicate_level"), result.get("review_completeness", 0), result.get("summary"),
                    json.dumps(result.get("strengths") or [], ensure_ascii=False),
                    json.dumps(result.get("weaknesses") or [], ensure_ascii=False),
                    json.dumps(result.get("evidence") or [], ensure_ascii=False),
                    json.dumps(result.get("comparisons") or {}, ensure_ascii=False),
                    json.dumps(result.get("next_actions") or [], ensure_ascii=False),
                    json.dumps(result.get("next_idea"), ensure_ascii=False) if result.get("next_idea") else None,
                    provider, model, timestamp, timestamp,
                ),
            )
        return self.get(review_id) or {}

    def create_rule(self, publication_id: str, dashboard: dict[str, Any] | None) -> dict[str, Any]:
        publication = self.publication_store.get(publication_id)
        if not publication:
            raise LookupError("未找到该发布记录")
        result = calculate_rule_review(publication, dashboard)
        source = {
            "latest_snapshot": publication.get("latest_snapshot"),
            "recent_notes": _recent_notes(dashboard, publication.get("platform_note_id")),
            "idea_scores": (publication.get("idea") or {}).get("scores"),
        }
        return self.save(publication_id, "rule", _stable_hash(source), result)

    def create_next_idea(self, publication_id: str, review_id: str, data: dict[str, Any], dashboard: dict[str, Any] | None) -> dict[str, Any]:
        publication = self.publication_store.get(publication_id)
        review = self.get(review_id)
        if not publication or not review or review["publication_id"] != publication_id:
            raise LookupError("未找到对应的发布记录或复盘")
        parent = publication.get("idea") or {}
        draft = {
            "title": data["title"], "primary_category": data.get("primary_category") or parent.get("primary_category") or "其他",
            "secondary_categories": parent.get("secondary_categories") or [],
            "target_audience": data.get("target_audience") or parent.get("target_audience"),
            "user_pain_point": data.get("user_pain_point") or parent.get("user_pain_point"),
            "core_value": data.get("core_value") or parent.get("core_value"),
            "angle": data.get("angle") or (review.get("next_idea") or {}).get("angle"),
            "hook": data.get("hook"), "outline": data.get("outline") or [],
            "content_format": data.get("content_format") or parent.get("content_format"),
            "asset_readiness": data.get("asset_readiness") or "unknown",
            "differentiation_level": data.get("differentiation_level") or "unknown",
            "notes": data.get("notes") or f"来自作品复盘：{publication.get('canonical_url')}",
            "account_id": parent.get("account_id"), "account_nickname": parent.get("account_nickname"),
        }
        idea = self.idea_store.create(draft, dashboard)
        with self.connect() as db:
            db.execute(
                """UPDATE content_ideas SET source_type='review',source_review_id=?,source_publication_id=?,
                   parent_idea_id=?,updated_at=? WHERE id=?""",
                (review_id, publication_id, publication["idea_id"], now_iso(), idea["id"]),
            )
        return self.idea_store.get(idea["id"]) or {}


reviews = ReviewStore()
