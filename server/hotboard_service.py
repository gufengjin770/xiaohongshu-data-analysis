from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import httpx

from .trend_service import build_trend_focus, calculate_trend


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "social_radar.db"
HOTBOARD_URL = "https://uapis.cn/api/v1/misc/hotboard?type=xiaohongshu"
CACHE_TTL = timedelta(minutes=8)

CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("AI科技", ("AI", "人工智能", "机器人", "科技", "数码", "手机", "电脑")),
    ("职场", ("职场", "工作", "面试", "上班", "副业", "简历")),
    ("校园教育", ("学习", "考试", "大学", "校园", "读书", "知识", "古诗")),
    ("美食", ("美食", "吃", "饭", "菜", "甜品", "奶茶", "咖啡", "烘焙", "馒头")),
    ("旅行", ("旅行", "旅游", "景区", "海边", "日落", "雪山", "古镇", "城市", "山", "湖")),
    ("摄影", ("拍照", "摄影", "出片", "相机", "镜头")),
    ("穿搭", ("穿搭", "衣服", "裙", "鞋", "包", "时尚", "显瘦")),
    ("美妆", ("妆", "口红", "护肤", "发型", "变美", "香水")),
    ("情感", ("情感", "恋爱", "分手", "爱情", "相亲", "婚姻")),
    ("亲子", ("宝宝", "育儿", "带娃", "妈妈", "亲子", "家庭")),
    ("家居", ("家居", "装修", "收纳", "房间", "卧室", "厨房", "家装")),
    ("健身", ("运动", "健身", "跑步", "瑜伽", "减脂", "球")),
    ("宠物", ("猫", "狗", "宠物", "萌宠")),
    ("手工", ("手工", "拼豆", "编织", "钩针", "制作", "DIY")),
    ("生活方式", ("日常", "生活", "教程", "清单", "家庭")),
    ("娱乐", ("电影", "综艺", "明星", "音乐", "演出", "剧", "游戏")),
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def topic_id(title: str) -> str:
    return hashlib.sha1(title.strip().encode("utf-8")).hexdigest()[:16]


def parse_hot_value(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().lower().replace(",", "")
    match = re.search(r"[-+]?\d+(?:\.\d+)?", text)
    if not match:
        return None
    number = float(match.group())
    suffix = text[match.end():].strip()
    if suffix.startswith(("w", "万")):
        number *= 10_000
    elif suffix.startswith("亿"):
        number *= 100_000_000
    elif suffix.startswith("k"):
        number *= 1_000
    return number


def classify_topic(title: str) -> tuple[str, list[str], list[str]]:
    matched: list[tuple[str, list[str]]] = []
    for category, words in CATEGORY_RULES:
        hits = [word for word in words if word.lower() in title.lower()]
        if hits:
            matched.append((category, hits))
    primary = matched[0][0] if matched else "其他"
    secondary = [category for category, _ in matched[1:]]
    keywords = list(dict.fromkeys(word for _, hits in matched for word in hits))
    if not keywords:
        keywords = [title]
    return primary, secondary, keywords[:6]


class HotboardStore:
    def __init__(self, path: Path = DB_PATH) -> None:
        self.path = path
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
                CREATE TABLE IF NOT EXISTS hotboard_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL,
                    source_update_time TEXT,
                    fetched_at TEXT NOT NULL,
                    raw_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hotboard_topics (
                    id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    title TEXT NOT NULL,
                    source_url TEXT,
                    cover TEXT,
                    category TEXT NOT NULL,
                    secondary_categories TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hotboard_snapshots (
                    batch_id INTEGER NOT NULL REFERENCES hotboard_batches(id) ON DELETE CASCADE,
                    topic_id TEXT NOT NULL REFERENCES hotboard_topics(id) ON DELETE CASCADE,
                    rank INTEGER,
                    hot_value_raw TEXT,
                    hot_value_numeric REAL,
                    tag TEXT,
                    extra_json TEXT NOT NULL,
                    PRIMARY KEY (batch_id, topic_id)
                );
                CREATE TABLE IF NOT EXISTS hotspot_analysis (
                    topic_id TEXT PRIMARY KEY REFERENCES hotboard_topics(id) ON DELETE CASCADE,
                    collected_at TEXT NOT NULL,
                    result_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hotspot_notes (
                    topic_id TEXT NOT NULL REFERENCES hotboard_topics(id) ON DELETE CASCADE,
                    note_id TEXT,
                    title TEXT,
                    author TEXT,
                    author_user_id TEXT,
                    like_count INTEGER,
                    collect_count INTEGER,
                    comment_count INTEGER,
                    share_count INTEGER,
                    canonical_url TEXT,
                    collected_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS hotspot_authors (
                    topic_id TEXT NOT NULL REFERENCES hotboard_topics(id) ON DELETE CASCADE,
                    author_key TEXT NOT NULL,
                    author_name TEXT,
                    author_user_id TEXT,
                    note_count INTEGER NOT NULL,
                    total_interaction REAL,
                    avg_interaction REAL,
                    collected_at TEXT NOT NULL,
                    PRIMARY KEY(topic_id, author_key)
                );
                CREATE TABLE IF NOT EXISTS hotspot_ai_analysis (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic_id TEXT NOT NULL REFERENCES hotboard_topics(id) ON DELETE CASCADE,
                    analysis_version TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    input_hash TEXT NOT NULL,
                    account_name TEXT,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(topic_id, analysis_version, input_hash)
                );
                CREATE INDEX IF NOT EXISTS idx_hotboard_batches_time ON hotboard_batches(fetched_at DESC);
                CREATE INDEX IF NOT EXISTS idx_hotboard_snapshots_topic ON hotboard_snapshots(topic_id, batch_id DESC);
                CREATE INDEX IF NOT EXISTS idx_hotspot_ai_topic ON hotspot_ai_analysis(topic_id, id DESC);
                """
            )

    def latest_batch(self) -> sqlite3.Row | None:
        with self.connect() as db:
            return db.execute("SELECT * FROM hotboard_batches WHERE platform='xiaohongshu' ORDER BY id DESC LIMIT 1").fetchone()

    def save_batch(self, raw: dict[str, Any], fetched_at: str) -> int:
        source_update_time = raw.get("update_time")
        items = raw.get("list") if isinstance(raw.get("list"), list) else []
        with self.connect() as db:
            cursor = db.execute(
                "INSERT INTO hotboard_batches(platform, source_update_time, fetched_at, raw_json) VALUES(?,?,?,?)",
                ("xiaohongshu", source_update_time, fetched_at, json.dumps(raw, ensure_ascii=False)),
            )
            batch_id = int(cursor.lastrowid)
            for position, raw_item in enumerate(items, start=1):
                if not isinstance(raw_item, dict) or not str(raw_item.get("title") or "").strip():
                    continue
                title = str(raw_item["title"]).strip()
                item_id = topic_id(title)
                category, secondary, keywords = classify_topic(title)
                extra = raw_item.get("extra") if isinstance(raw_item.get("extra"), dict) else {}
                cover = raw_item.get("cover") or extra.get("cover")
                rank = raw_item.get("index") if isinstance(raw_item.get("index"), int) else position
                raw_hot = raw_item.get("hot_value")
                db.execute(
                    """INSERT INTO hotboard_topics(id,platform,title,source_url,cover,category,secondary_categories,keywords,first_seen_at,last_seen_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET source_url=excluded.source_url,cover=COALESCE(excluded.cover,hotboard_topics.cover),
                       category=excluded.category,secondary_categories=excluded.secondary_categories,keywords=excluded.keywords,last_seen_at=excluded.last_seen_at""",
                    (item_id, "xiaohongshu", title, raw_item.get("url"), cover, category,
                     json.dumps(secondary, ensure_ascii=False), json.dumps(keywords, ensure_ascii=False), fetched_at, fetched_at),
                )
                db.execute(
                    "INSERT INTO hotboard_snapshots(batch_id,topic_id,rank,hot_value_raw,hot_value_numeric,tag,extra_json) VALUES(?,?,?,?,?,?,?)",
                    (batch_id, item_id, rank, None if raw_hot is None else str(raw_hot), parse_hot_value(raw_hot), extra.get("type"), json.dumps(extra, ensure_ascii=False)),
                )
        return batch_id

    def build_response(self, batch_id: int, *, cached: bool, stale_error: str | None = None) -> dict[str, Any]:
        with self.connect() as db:
            batch = db.execute("SELECT * FROM hotboard_batches WHERE id=?", (batch_id,)).fetchone()
            if batch is None:
                raise LookupError("热榜快照不存在")
            batch_count = int(db.execute("SELECT COUNT(*) FROM hotboard_batches WHERE platform='xiaohongshu'").fetchone()[0])
            rows = db.execute(
                """SELECT t.*,s.rank,s.hot_value_raw,s.hot_value_numeric,s.tag,s.extra_json
                   FROM hotboard_snapshots s JOIN hotboard_topics t ON t.id=s.topic_id
                   WHERE s.batch_id=? ORDER BY s.rank""", (batch_id,),
            ).fetchall()
            histories: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for snapshot in db.execute(
                """SELECT s.topic_id,s.rank,s.hot_value_raw AS hot_value,s.hot_value_numeric,b.source_update_time,b.fetched_at
                   FROM hotboard_snapshots s JOIN hotboard_batches b ON b.id=s.batch_id
                   WHERE b.platform='xiaohongshu' AND b.id<=? ORDER BY b.id DESC""", (batch_id,),
            ):
                histories[snapshot["topic_id"]].append(dict(snapshot))
            items: list[dict[str, Any]] = []
            for row in rows:
                trend = calculate_trend(histories[row["id"]])
                items.append({
                    "id": row["id"], "rank": row["rank"], "title": row["title"],
                    "hot_value": row["hot_value_raw"], "hot_value_numeric": row["hot_value_numeric"],
                    "url": row["source_url"], "cover": row["cover"], "tag": row["tag"],
                    "extra": json.loads(row["extra_json"]), "category": row["category"],
                    "secondary_categories": json.loads(row["secondary_categories"]),
                    "keywords": json.loads(row["keywords"]), "trend": trend,
                    "has_history": trend["snapshot_count"] > 1, "has_analysis": self.get_analysis(row["id"]) is not None,
                })
            counts = Counter(item["category"] for item in items)
            status_counts = Counter(item["trend"]["status"] for item in items)
            categories = [{"name": key, "count": value} for key, value in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))]
            return {
                "platform": "xiaohongshu", "source": "uapis", "source_update_time": batch["source_update_time"],
                "fetched_at": batch["fetched_at"], "cached": cached, "stale": bool(stale_error), "warning": stale_error,
                "count": len(items), "categories": categories, "items": items,
                "trend_focus": build_trend_focus(items),
                "overview": {
                    "topic_count": len(items),
                    "rising_count": status_counts["fast_rising"] + status_counts["rising"],
                    "trend_status_counts": dict(status_counts),
                    "category_count": len(categories),
                    "highest_hot_value": items[0]["hot_value"] if items else None,
                    "leading_category": categories[0]["name"] if categories else None,
                    "historical_snapshots": batch_count,
                },
            }

    def get_topic(self, item_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM hotboard_topics WHERE id=?", (item_id,)).fetchone()
            if not row:
                return None
            history = [dict(item) for item in db.execute(
                """SELECT s.rank,s.hot_value_raw AS hot_value,s.hot_value_numeric,b.source_update_time,b.fetched_at
                   FROM hotboard_snapshots s JOIN hotboard_batches b ON b.id=s.batch_id
                   WHERE s.topic_id=? ORDER BY b.id DESC LIMIT 24""", (item_id,),
            )]
            trend = calculate_trend(history)
            return {
                "id": row["id"], "title": row["title"], "url": row["source_url"], "cover": row["cover"],
                "category": row["category"], "secondary_categories": json.loads(row["secondary_categories"]),
                "keywords": json.loads(row["keywords"]), "first_seen_at": row["first_seen_at"], "last_seen_at": row["last_seen_at"],
                "history": history, "trend": trend, "analysis": self.get_analysis(item_id),
            }

    def save_analysis(self, item_id: str, result: dict[str, Any]) -> None:
        collected_at = str(result.get("collected_at") or now_iso())
        with self.connect() as db:
            db.execute(
                "INSERT INTO hotspot_analysis(topic_id,collected_at,result_json) VALUES(?,?,?) ON CONFLICT(topic_id) DO UPDATE SET collected_at=excluded.collected_at,result_json=excluded.result_json",
                (item_id, collected_at, json.dumps(result, ensure_ascii=False)),
            )
            db.execute("DELETE FROM hotspot_notes WHERE topic_id=?", (item_id,))
            for note in result.get("notes") or []:
                db.execute(
                    """INSERT INTO hotspot_notes(topic_id,note_id,title,author,author_user_id,like_count,collect_count,comment_count,share_count,canonical_url,collected_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (item_id, note.get("note_id"), note.get("title"), note.get("author_name"), note.get("author_user_id"),
                     note.get("like_count"), note.get("collect_count"), note.get("comment_count"), note.get("share_count"), note.get("canonical_url"), collected_at),
                )
            db.execute("DELETE FROM hotspot_authors WHERE topic_id=?", (item_id,))
            for author in result.get("authors") or []:
                db.execute(
                    """INSERT INTO hotspot_authors(topic_id,author_key,author_name,author_user_id,note_count,total_interaction,avg_interaction,collected_at)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (item_id, author.get("author_key"), author.get("author_name"), author.get("author_user_id"), author.get("note_count") or 0,
                     author.get("total_interaction"), author.get("avg_interaction"), collected_at),
                )

    def get_analysis(self, item_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT result_json FROM hotspot_analysis WHERE topic_id=?", (item_id,)).fetchone()
            return json.loads(row["result_json"]) if row else None

    def get_ai_analysis(self, item_id: str, input_hash: str | None = None) -> dict[str, Any] | None:
        with self.connect() as db:
            if input_hash:
                row = db.execute(
                    "SELECT * FROM hotspot_ai_analysis WHERE topic_id=? AND analysis_version=? AND input_hash=? ORDER BY id DESC LIMIT 1",
                    (item_id, "v1", input_hash),
                ).fetchone()
            else:
                row = db.execute("SELECT * FROM hotspot_ai_analysis WHERE topic_id=? ORDER BY id DESC LIMIT 1", (item_id,)).fetchone()
            if not row:
                return None
            return {
                "topic_id": row["topic_id"], "analysis_version": row["analysis_version"],
                "provider": row["provider"], "model": row["model"], "input_hash": row["input_hash"],
                "account_name": row["account_name"], "result": json.loads(row["result_json"]),
                "created_at": row["created_at"],
            }

    def save_ai_analysis(self, item_id: str, *, provider: str, model: str, input_hash: str, account_name: str | None, result: dict[str, Any]) -> dict[str, Any]:
        created_at = now_iso()
        with self.connect() as db:
            db.execute(
                """INSERT INTO hotspot_ai_analysis(topic_id,analysis_version,provider,model,input_hash,account_name,result_json,created_at)
                   VALUES(?,?,?,?,?,?,?,?)
                   ON CONFLICT(topic_id,analysis_version,input_hash) DO UPDATE SET provider=excluded.provider,model=excluded.model,
                   account_name=excluded.account_name,result_json=excluded.result_json,created_at=excluded.created_at""",
                (item_id, "v1", provider, model, input_hash, account_name, json.dumps(result, ensure_ascii=False), created_at),
            )
        return self.get_ai_analysis(item_id, input_hash) or {}


store = HotboardStore()


def get_hotboard(force: bool = False) -> dict[str, Any]:
    latest = store.latest_batch()
    if latest and not force:
        fetched_at = datetime.fromisoformat(latest["fetched_at"])
        if datetime.now(timezone.utc) - fetched_at < CACHE_TTL:
            return store.build_response(int(latest["id"]), cached=True)
    try:
        headers = {"Accept": "application/json", "User-Agent": "Social-Radar/0.2 (+local-workbench)"}
        with httpx.Client(timeout=25, follow_redirects=True, trust_env=False) as client:
            response = client.get(HOTBOARD_URL, headers=headers)
        response.raise_for_status()
        raw = response.json()
        if not isinstance(raw, dict) or raw.get("type") != "xiaohongshu" or not isinstance(raw.get("list"), list):
            raise RuntimeError("UApi 返回结构不符合预期，未找到小红书 list")
        if not any(isinstance(item, dict) and str(item.get("title") or "").strip() for item in raw["list"]):
            raise RuntimeError("UApi 可访问，但没有真实热点标题")
        fetched_at = now_iso()
        batch_id = store.save_batch(raw, fetched_at)
        return store.build_response(batch_id, cached=False)
    except Exception as exc:
        if latest:
            return store.build_response(int(latest["id"]), cached=True, stale_error=f"实时刷新失败，正在显示最近快照：{exc}")
        raise RuntimeError(f"无法获取 UApi 小红书热榜：{exc}") from exc
