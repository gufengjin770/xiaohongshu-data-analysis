from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Iterator

from .hotboard_service import DB_PATH, HotboardStore, store as hotboard_store


SCORE_KEYS = ("opportunity", "user_demand", "account_match", "asset_readiness", "differentiation")
SCORE_COLUMNS = {
    "opportunity": "opportunity_score",
    "user_demand": "user_demand_score",
    "account_match": "account_match_score",
    "asset_readiness": "asset_readiness_score",
    "differentiation": "differentiation_score",
}
JSON_COLUMNS = {"secondary_categories", "outline", "score_reason", "score_sources", "score_overrides"}
ASSET_SCORES = {"ready": 20, "partial": 15, "minor": 12, "major": 6, "unknown": 10}
DIFFERENTIATION_SCORES = {"clear": 20, "some": 14, "homogeneous": 7}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _clean_title(value: str) -> str:
    return " ".join(value.strip().lower().split())


class DuplicateIdeaError(RuntimeError):
    def __init__(self, existing: dict[str, Any]) -> None:
        super().__init__("这个热点下已经存在相似选题")
        self.existing = existing


def _opportunity_score(topic: dict[str, Any] | None) -> tuple[int | None, dict[str, Any]]:
    if not topic:
        return None, {"source": "rule", "limited": True, "reasons": ["手动选题没有热点来源，因此不计算热点机会。"]}
    trend = topic.get("trend") or {}
    status = trend.get("status")
    status_points = {"fast_rising": 16, "rising": 14, "new": 14, "stable": 10, "falling": 6}.get(status, 8)
    rank = trend.get("current_rank")
    rank_points = 4 if isinstance(rank, int) and rank <= 3 else 3 if isinstance(rank, int) and rank <= 10 else 2 if isinstance(rank, int) and rank <= 20 else 1
    score = min(20, status_points + rank_points)
    status_text = {"fast_rising": "快速上升", "rising": "正在上升", "new": "新上榜", "stable": "高位或热度稳定", "falling": "热度回落"}.get(status, "趋势数据有限")
    reasons = [f"真实热榜趋势为“{status_text}”，趋势规则计 {status_points} 分。"]
    reasons.append(f"加入时排名 #{rank}，排名规则加 {rank_points} 分。" if rank else "当前排名缺失，排名规则仅加 1 分。")
    if trend.get("hot_change_percent") is not None:
        reasons.append(f"较上期真实热度变化 {trend['hot_change_percent']:+.1f}%。")
    return score, {"source": "rule", "limited": trend.get("snapshot_count", 0) < 2, "reasons": reasons}


def _band(value: float, bands: tuple[tuple[float, int], ...]) -> int:
    for threshold, points in bands:
        if value >= threshold:
            return points
    return 0


def _user_demand_score(analysis: dict[str, Any] | None) -> tuple[int | None, dict[str, Any]]:
    notes = (analysis or {}).get("notes") or []
    sample_count = int((analysis or {}).get("actual_search_notes") or len(notes))
    if sample_count <= 0:
        return None, {"source": "rule", "limited": True, "reasons": ["尚无热点研究样本，用户需求暂未评分。"]}
    coverage = 6 if sample_count >= 20 else 5 if sample_count >= 10 else 4 if sample_count >= 5 else 2
    collects = [float(note["collect_count"]) for note in notes if isinstance(note.get("collect_count"), (int, float))]
    comments = [float(note["comment_count"]) for note in notes if isinstance(note.get("comment_count"), (int, float))]
    limited = len(collects) < 3 or len(comments) < 3
    if collects:
        avg_collect = mean(collects)
        collect_points = _band(avg_collect, ((10_000, 8), (3_000, 7), (1_000, 6), (300, 5), (100, 4), (1, 2)))
        collect_reason = f"{len(collects)} 篇有收藏数据，平均收藏 {avg_collect:.0f}，计 {collect_points}/8。"
    else:
        collect_points = 4
        collect_reason = "收藏数据不足，采用透明的中性值 4/8。"
    if comments:
        avg_comment = mean(comments)
        comment_points = _band(avg_comment, ((1_000, 6), (300, 5), (100, 4), (30, 3), (1, 2)))
        comment_reason = f"{len(comments)} 篇有评论数据，平均评论 {avg_comment:.0f}，计 {comment_points}/6。"
    else:
        comment_points = 3
        comment_reason = "评论数据不足，采用透明的中性值 3/6。"
    return min(20, coverage + collect_points + comment_points), {
        "source": "rule", "limited": limited,
        "reasons": [f"真实搜索样本 {sample_count} 篇，样本覆盖计 {coverage}/6。", collect_reason, comment_reason],
    }


def _account_text(dashboard: dict[str, Any]) -> str:
    profile = dashboard.get("profile") or {}
    values = [profile.get("description") or "", " ".join(profile.get("tags") or [])]
    for note in dashboard.get("notes") or []:
        values.extend([note.get("title") or "", " ".join(note.get("hashtags") or [])])
    return " ".join(values).lower()


def _account_match_score(idea: dict[str, Any], topic: dict[str, Any] | None, dashboard: dict[str, Any] | None, ai: dict[str, Any] | None) -> tuple[int | None, dict[str, Any]]:
    if not dashboard or not (dashboard.get("profile") or {}).get("user_id"):
        return None, {"source": "rule", "limited": True, "reasons": ["未找到已完成的账号自查数据，账号匹配暂未评分。"]}
    ai_match = ((ai or {}).get("result") or {}).get("account_match")
    if isinstance(ai_match, dict) and isinstance(ai_match.get("account_match_score"), (int, float)):
        raw = max(0, min(100, float(ai_match["account_match_score"])))
        score = round(raw / 5)
        reasons = list(ai_match.get("match_reasons") or [])[:4]
        reasons.insert(0, f"AI Match {raw:.0f}/100 透明换算为 {score}/20。")
        return score, {"source": "ai", "limited": False, "reasons": reasons}
    account_text = _account_text(dashboard)
    candidates: list[str] = [idea.get("primary_category") or ""]
    candidates.extend(idea.get("secondary_categories") or [])
    if topic:
        candidates.extend(topic.get("keywords") or [])
    candidates = list(dict.fromkeys(str(value).strip().lower() for value in candidates if str(value).strip() and str(value).strip() != "其他"))
    matches = [value for value in candidates if value in account_text]
    score = min(20, 4 + len(matches) * 4)
    reasons = [f"基于最近账号自查的简介、标签和历史作品做关键词规则匹配，命中 {len(matches)} 项。"]
    reasons.append(f"命中：{'、'.join(matches[:5])}。" if matches else "未发现明确内容领域重合，当前规则仅给基础匹配分。")
    return score, {"source": "rule", "limited": True, "reasons": reasons}


def _asset_score(level: str) -> tuple[int, dict[str, Any]]:
    score = ASSET_SCORES.get(level, 10)
    labels = {"ready": "素材已齐全", "partial": "已有部分素材", "minor": "需要少量准备", "major": "需要大量准备", "unknown": "素材情况暂不确定"}
    return score, {"source": "manual", "limited": False, "reasons": [f"人工选择“{labels.get(level, '暂不确定')}”，按固定映射计 {score}/20。"]}


def _differentiation_score(level: str, ai: dict[str, Any] | None) -> tuple[int | None, dict[str, Any]]:
    if level in DIFFERENTIATION_SCORES:
        score = DIFFERENTIATION_SCORES[level]
        label = {"clear": "明显差异化", "some": "有一定差异", "homogeneous": "比较同质"}[level]
        return score, {"source": "manual", "limited": False, "reasons": [f"人工选择“{label}”，按固定映射计 {score}/20。"]}
    hotspot = ((ai or {}).get("result") or {}).get("hotspot")
    saturation = hotspot.get("saturation") if isinstance(hotspot, dict) else None
    mapping = {"low": 20, "medium": 14, "high": 7}
    if saturation in mapping:
        score = mapping[saturation]
        label = {"low": "较低", "medium": "中等", "high": "较高"}[saturation]
        reasons = [f"AI 基于已采集热门样本判断内容拥挤度{label}，按固定映射计 {score}/20。"]
        reasons.extend(list(hotspot.get("opportunity_gaps") or [])[:3])
        return score, {"source": "ai", "limited": False, "reasons": reasons}
    return None, {"source": "rule", "limited": True, "reasons": ["未进行人工判断且没有可用 AI 样本结论，差异化暂未评分。"]}


def calculate_idea_score(
    idea: dict[str, Any], *, topic: dict[str, Any] | None, analysis: dict[str, Any] | None,
    dashboard: dict[str, Any] | None, ai: dict[str, Any] | None, overrides: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Calculate all business scores on the server; unknown dimensions remain null."""
    pairs = {
        "opportunity": _opportunity_score(topic),
        "user_demand": _user_demand_score(analysis) if topic else (None, {"source": "rule", "limited": True, "reasons": ["手动选题没有热点研究样本，用户需求暂未评分。"]}),
        "account_match": _account_match_score(idea, topic, dashboard, ai),
        "asset_readiness": _asset_score(str(idea.get("asset_readiness") or "unknown")),
        "differentiation": _differentiation_score(str(idea.get("differentiation_level") or "unknown"), ai),
    }
    scores: dict[str, int | float | None] = {}
    reasons: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for key, (score, detail) in pairs.items():
        if overrides and key in overrides:
            original = score
            score = max(0, min(20, float(overrides[key])))
            detail = {**detail, "source": "manual", "base_score": original, "reasons": [f"人工调整为 {score:g}/20；原始评分为 {original if original is not None else '暂未评分'}。", *detail["reasons"]]}
        scores[key] = score
        reasons[key] = detail
        sources[key] = detail["source"]
    known = [float(value) for value in scores.values() if value is not None]
    completeness = len(known) / len(SCORE_KEYS)
    total = round(sum(known), 1) if known else None
    if completeness < 1:
        recommendation = "pending_data"
    elif total is not None and total >= 85:
        recommendation = "strong_recommend"
    elif total is not None and total >= 75:
        recommendation = "recommend"
    elif total is not None and total >= 60:
        recommendation = "consider"
    else:
        recommendation = "low_priority"
    return {
        "scores": scores, "total_score": total, "score_completeness": round(completeness, 2),
        "known_score_max": len(known) * 20, "recommendation": recommendation,
        "score_reason": reasons, "score_sources": sources,
    }


class ContentIdeaStore:
    def __init__(self, path: Path = DB_PATH, topics: HotboardStore = hotboard_store) -> None:
        self.path = path
        self.topics = topics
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
                CREATE TABLE IF NOT EXISTS content_ideas (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    account_id TEXT,
                    account_nickname TEXT,
                    source_type TEXT NOT NULL,
                    source_topic_id TEXT,
                    source_topic_title TEXT,
                    source_url TEXT,
                    primary_category TEXT NOT NULL,
                    secondary_categories_json TEXT NOT NULL,
                    idea_type TEXT,
                    target_audience TEXT,
                    user_pain_point TEXT,
                    core_value TEXT,
                    angle TEXT,
                    hook TEXT,
                    outline_json TEXT NOT NULL,
                    content_format TEXT,
                    generated_by_ai INTEGER NOT NULL DEFAULT 0,
                    rank_at_creation INTEGER,
                    hot_value_at_creation TEXT,
                    hot_value_numeric_at_creation REAL,
                    trend_at_creation TEXT,
                    opportunity_score REAL,
                    user_demand_score REAL,
                    account_match_score REAL,
                    asset_readiness_score REAL,
                    differentiation_score REAL,
                    total_score REAL,
                    score_completeness REAL NOT NULL,
                    score_reason_json TEXT NOT NULL,
                    score_sources_json TEXT NOT NULL,
                    score_overrides_json TEXT NOT NULL,
                    asset_readiness TEXT NOT NULL,
                    differentiation_level TEXT NOT NULL,
                    recommendation TEXT NOT NULL,
                    status TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    notes TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS idea_score_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    idea_id TEXT NOT NULL REFERENCES content_ideas(id) ON DELETE CASCADE,
                    opportunity_score REAL,
                    user_demand_score REAL,
                    account_match_score REAL,
                    asset_readiness_score REAL,
                    differentiation_score REAL,
                    total_score REAL,
                    score_completeness REAL NOT NULL,
                    score_reason_json TEXT NOT NULL,
                    score_sources_json TEXT NOT NULL,
                    calculated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_content_ideas_created ON content_ideas(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_content_ideas_score ON content_ideas(total_score DESC);
                CREATE INDEX IF NOT EXISTS idx_content_ideas_topic ON content_ideas(source_topic_id, title);
                CREATE INDEX IF NOT EXISTS idx_idea_score_history_idea ON idea_score_history(idea_id, id DESC);
                """
            )
            columns = {row["name"] for row in db.execute("PRAGMA table_info(content_ideas)")}
            for name in ("source_review_id", "source_publication_id", "parent_idea_id"):
                if name not in columns:
                    db.execute(f"ALTER TABLE content_ideas ADD COLUMN {name} TEXT")

    @staticmethod
    def _account(data: dict[str, Any], dashboard: dict[str, Any] | None) -> None:
        profile = (dashboard or {}).get("profile") or {}
        data["account_id"] = data.get("account_id") or profile.get("user_id")
        data["account_nickname"] = data.get("account_nickname") or profile.get("nickname")

    def _topic_context(self, topic_id: str | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
        if not topic_id:
            return None, None, None
        topic = self.topics.get_topic(topic_id)
        analysis = self.topics.get_analysis(topic_id) if topic else None
        ai = self.topics.get_ai_analysis(topic_id) if topic else None
        return topic, analysis, ai

    def duplicate(self, topic_id: str, title: str) -> dict[str, Any] | None:
        with self.connect() as db:
            rows = db.execute("SELECT id,title FROM content_ideas WHERE source_topic_id=? AND status!='archived'", (topic_id,)).fetchall()
        normalized = _clean_title(title)
        for row in rows:
            if _clean_title(row["title"]) == normalized:
                return self.get(row["id"])
        return None

    def create(self, data: dict[str, Any], dashboard: dict[str, Any] | None, *, topic_id: str | None = None, force: bool = False) -> dict[str, Any]:
        data = dict(data)
        data.pop("force", None)
        self._account(data, dashboard)
        topic, analysis, ai = self._topic_context(topic_id)
        if topic_id and not topic:
            raise LookupError("未找到来源热点")
        if topic_id and not force:
            existing = self.duplicate(topic_id, data["title"])
            if existing:
                raise DuplicateIdeaError(existing)
        data["id"] = uuid.uuid4().hex
        data["source_type"] = "hotspot" if topic_id else "manual"
        data["source_topic_id"] = topic_id
        data["source_topic_title"] = topic.get("title") if topic else None
        data["source_url"] = topic.get("url") if topic else None
        data["primary_category"] = (topic or {}).get("category") or data.get("primary_category") or "其他"
        data["secondary_categories"] = (topic or {}).get("secondary_categories") or data.get("secondary_categories") or []
        trend = (topic or {}).get("trend") or {}
        data["rank_at_creation"] = trend.get("current_rank")
        data["hot_value_at_creation"] = trend.get("current_hot_value_raw")
        data["hot_value_numeric_at_creation"] = trend.get("current_hot_value")
        data["trend_at_creation"] = trend.get("status")
        data.setdefault("generated_by_ai", False)
        data.setdefault("outline", [])
        data.setdefault("asset_readiness", "unknown")
        data.setdefault("differentiation_level", "unknown")
        data.setdefault("status", "idea")
        data.setdefault("priority", "normal")
        score = calculate_idea_score(data, topic=topic, analysis=analysis, dashboard=dashboard, ai=ai)
        timestamp = now_iso()
        row = {
            **data,
            "secondary_categories_json": _json(data.pop("secondary_categories")),
            "outline_json": _json(data.pop("outline")),
            "generated_by_ai": int(bool(data.get("generated_by_ai"))),
            **{SCORE_COLUMNS[key]: value for key, value in score["scores"].items()},
            "total_score": score["total_score"], "score_completeness": score["score_completeness"],
            "score_reason_json": _json(score["score_reason"]), "score_sources_json": _json(score["score_sources"]),
            "score_overrides_json": "{}", "recommendation": score["recommendation"],
            "created_at": timestamp, "updated_at": timestamp,
        }
        allowed = self._columns()
        row = {key: value for key, value in row.items() if key in allowed}
        with self.connect() as db:
            columns = list(row)
            db.execute(f"INSERT INTO content_ideas ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", [row[key] for key in columns])
            self._save_history(db, data["id"], score, timestamp)
        return self.get(data["id"])

    def _columns(self) -> set[str]:
        with self.connect() as db:
            return {row["name"] for row in db.execute("PRAGMA table_info(content_ideas)")}

    def _save_history(self, db: sqlite3.Connection, idea_id: str, score: dict[str, Any], timestamp: str) -> None:
        values = [score["scores"][key] for key in SCORE_KEYS]
        db.execute(
            """INSERT INTO idea_score_history(idea_id,opportunity_score,user_demand_score,account_match_score,asset_readiness_score,differentiation_score,total_score,score_completeness,score_reason_json,score_sources_json,calculated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (idea_id, *values, score["total_score"], score["score_completeness"], _json(score["score_reason"]), _json(score["score_sources"]), timestamp),
        )

    def _raw(self, idea_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM content_ideas WHERE id=?", (idea_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["secondary_categories"] = json.loads(data.pop("secondary_categories_json"))
        data["outline"] = json.loads(data.pop("outline_json"))
        data["score_reason"] = json.loads(data.pop("score_reason_json"))
        data["score_sources"] = json.loads(data.pop("score_sources_json"))
        data["score_overrides"] = json.loads(data.pop("score_overrides_json"))
        data["generated_by_ai"] = bool(data["generated_by_ai"])
        return data

    def _current_hotspot(self, topic_id: str | None) -> dict[str, Any] | None:
        if not topic_id:
            return None
        with self.connect() as db:
            latest = db.execute("SELECT id FROM hotboard_batches WHERE platform='xiaohongshu' ORDER BY id DESC LIMIT 1").fetchone()
            snapshot = db.execute("SELECT rank,hot_value_raw,hot_value_numeric FROM hotboard_snapshots WHERE batch_id=? AND topic_id=?", (latest["id"], topic_id)).fetchone() if latest else None
        topic = self.topics.get_topic(topic_id)
        if not topic:
            return {"on_board": False, "status": "off_board", "rank": None, "hot_value": None, "trend": "off_board"}
        if not snapshot:
            return {"on_board": False, "status": "off_board", "rank": None, "hot_value": None, "trend": "off_board", "last_seen_at": topic.get("last_seen_at")}
        trend = topic.get("trend") or {}
        return {
            "on_board": True, "status": trend.get("status"), "rank": snapshot["rank"],
            "hot_value": snapshot["hot_value_raw"], "hot_value_numeric": snapshot["hot_value_numeric"],
            "trend": trend.get("status"), "rank_change": trend.get("rank_change"), "hot_change_percent": trend.get("hot_change_percent"),
        }

    def get(self, idea_id: str) -> dict[str, Any] | None:
        data = self._raw(idea_id)
        if not data:
            return None
        data["scores"] = {key: data[SCORE_COLUMNS[key]] for key in SCORE_KEYS}
        data["known_score_max"] = sum(value is not None for value in data["scores"].values()) * 20
        data["current_hotspot"] = self._current_hotspot(data.get("source_topic_id"))
        current = data["current_hotspot"] or {}
        data["hotspot_alert"] = "off_board" if current.get("on_board") is False else "falling" if current.get("trend") == "falling" else None
        analysis = self.topics.get_analysis(data["source_topic_id"]) if data.get("source_topic_id") else None
        data["source_research"] = {
            "note_count": int((analysis or {}).get("actual_search_notes") or len((analysis or {}).get("notes") or [])),
            "detail_note_count": int((analysis or {}).get("actual_detail_notes") or 0),
            "author_count": len((analysis or {}).get("authors") or []),
        } if data.get("source_topic_id") else None
        with self.connect() as db:
            has_table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='content_projects'").fetchone()
            project = db.execute("SELECT id,status FROM content_projects WHERE idea_id=? AND platform='xiaohongshu'", (idea_id,)).fetchone() if has_table else None
        data["has_content_project"] = project is not None
        data["content_project_id"] = project["id"] if project else None
        data["content_project_status"] = project["status"] if project else None
        return data

    def list(self, *, search: str | None = None, source_type: str | None = None, status: str | None = None, category: str | None = None, sort: str = "total_score") -> dict[str, Any]:
        clauses = ["1=1"]
        params: list[Any] = []
        if search:
            clauses.append("(title LIKE ? OR angle LIKE ? OR source_topic_title LIKE ?)")
            params.extend([f"%{search}%"] * 3)
        if source_type:
            clauses.append("source_type=?"); params.append(source_type)
        if status:
            clauses.append("status=?"); params.append(status)
        if category:
            clauses.append("primary_category=?"); params.append(category)
        order = {"total_score": "total_score DESC,score_completeness DESC,created_at DESC", "created_at": "created_at DESC", "opportunity": "opportunity_score DESC,created_at DESC", "account_match": "account_match_score DESC,created_at DESC"}.get(sort, "total_score DESC,score_completeness DESC,created_at DESC")
        with self.connect() as db:
            ids = [row["id"] for row in db.execute(f"SELECT id FROM content_ideas WHERE {' AND '.join(clauses)} ORDER BY {order}", params)]
        items = [item for item in (self.get(idea_id) for idea_id in ids) if item]
        active = [item for item in items if item["status"] != "archived"]
        summary = {
            "all": len(active),
            "high_priority": sum(item["score_completeness"] == 1 and (item["total_score"] or 0) >= 80 for item in active),
            "pending_creation": sum(item["status"] in {"idea", "planned"} for item in active),
            "creating": sum(item["status"] == "creating" for item in active),
        }
        today = sorted((item for item in active if item["status"] in {"idea", "planned"}), key=lambda item: (item["total_score"] or -1, item["score_completeness"]), reverse=True)[:3]
        return {"items": items, "summary": summary, "today_priority": today}

    def update(self, idea_id: str, changes: dict[str, Any], dashboard: dict[str, Any] | None) -> dict[str, Any] | None:
        existing = self._raw(idea_id)
        if not existing:
            return None
        overrides = dict(existing.get("score_overrides") or {})
        incoming_overrides = changes.pop("score_overrides", None)
        if incoming_overrides is not None:
            for key, value in incoming_overrides.items():
                if value is None:
                    overrides.pop(key, None)
                else:
                    overrides[key] = value
        existing.update(changes)
        existing["score_overrides"] = overrides
        timestamp = now_iso()
        writable: dict[str, Any] = {}
        aliases = {"secondary_categories": "secondary_categories_json", "outline": "outline_json"}
        for key, value in changes.items():
            column = aliases.get(key, key)
            writable[column] = _json(value) if key in aliases else value
        writable["score_overrides_json"] = _json(overrides)
        writable["updated_at"] = timestamp
        with self.connect() as db:
            db.execute(f"UPDATE content_ideas SET {','.join(f'{key}=?' for key in writable)} WHERE id=?", [*writable.values(), idea_id])
        return self.recalculate(idea_id, dashboard)

    def recalculate(self, idea_id: str, dashboard: dict[str, Any] | None) -> dict[str, Any] | None:
        idea = self._raw(idea_id)
        if not idea:
            return None
        topic, analysis, ai = self._topic_context(idea.get("source_topic_id"))
        score = calculate_idea_score(idea, topic=topic, analysis=analysis, dashboard=dashboard, ai=ai, overrides=idea.get("score_overrides"))
        timestamp = now_iso()
        values = {SCORE_COLUMNS[key]: value for key, value in score["scores"].items()}
        values.update({"total_score": score["total_score"], "score_completeness": score["score_completeness"], "score_reason_json": _json(score["score_reason"]), "score_sources_json": _json(score["score_sources"]), "recommendation": score["recommendation"], "updated_at": timestamp})
        with self.connect() as db:
            db.execute(f"UPDATE content_ideas SET {','.join(f'{key}=?' for key in values)} WHERE id=?", [*values.values(), idea_id])
            self._save_history(db, idea_id, score, timestamp)
        return self.get(idea_id)

    def history(self, idea_id: str) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM idea_score_history WHERE idea_id=? ORDER BY id DESC", (idea_id,)).fetchall()
        result = []
        for row in rows:
            data = dict(row)
            data["scores"] = {key: data[SCORE_COLUMNS[key]] for key in SCORE_KEYS}
            data["score_reason"] = json.loads(data.pop("score_reason_json"))
            data["score_sources"] = json.loads(data.pop("score_sources_json"))
            result.append(data)
        return result

    def delete(self, idea_id: str) -> bool:
        with self.connect() as db:
            cursor = db.execute("DELETE FROM content_ideas WHERE id=?", (idea_id,))
            return cursor.rowcount > 0


ideas = ContentIdeaStore()
