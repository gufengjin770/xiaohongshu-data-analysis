from __future__ import annotations

import asyncio
import hashlib
import json
import os
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .hotboard_service import now_iso, store


ANALYSIS_VERSION = "v1"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HotspotPatterns(StrictModel):
    hotspot_summary: str
    why_it_is_working: list[str]
    popular_content_patterns: list[str]
    title_patterns: list[str]
    hook_patterns: list[str]
    common_hashtags: list[str]
    content_formats: list[str]
    saturation: Literal["low", "medium", "high"]
    opportunity_gaps: list[str]


class AccountMatch(StrictModel):
    account_match_score: int = Field(ge=0, le=100)
    match_level: Literal["low", "medium", "high"]
    match_reasons: list[str]
    risks: list[str]
    recommended_strategy: str


class ContentIdea(StrictModel):
    title: str
    angle: str
    why_this_angle: str
    hook: str
    format: Literal["image", "video", "either"]
    outline: list[str]
    reference_pattern: str


class HotspotAIResult(StrictModel):
    hotspot: HotspotPatterns
    account_match: AccountMatch | None
    content_ideas: list[ContentIdea] = Field(min_length=5, max_length=5)


@dataclass(frozen=True)
class AISettings:
    provider: str
    model: str
    api_key: str
    base_url: str


def settings() -> AISettings | None:
    key = os.getenv("AI_API_KEY") or os.getenv("OPENAI_API_KEY") or os.getenv("HOT_RADAR_AI_API_KEY")
    provider = (os.getenv("AI_PROVIDER") or "openai").strip().lower()
    model = (os.getenv("AI_MODEL") or "").strip()
    if not key or not model:
        return None
    default_url = "https://api.openai.com/v1" if provider == "openai" else ""
    base_url = (os.getenv("AI_BASE_URL") or default_url).rstrip("/")
    if not base_url:
        return None
    return AISettings(provider=provider, model=model, api_key=key, base_url=base_url)


def public_ai_status() -> dict[str, Any]:
    current = settings()
    return {
        "configured": current is not None,
        "provider": current.provider if current else None,
        "model": current.model if current else None,
        "message": "AI 热点分析可用" if current else "AI 分析未配置；请设置 AI_PROVIDER、AI_API_KEY 和 AI_MODEL",
    }


def _note_input(note: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": note.get("title"), "description": note.get("description"),
        "hashtags": note.get("hashtags") or [], "like_count": note.get("like_count"),
        "collect_count": note.get("collect_count"), "comment_count": note.get("comment_count"),
        "publish_display": note.get("publish_display"), "author": note.get("author_name"),
        "type": note.get("type"),
    }


def _account_input(dashboard: dict[str, Any] | None) -> dict[str, Any] | None:
    if not dashboard:
        return None
    profile = dashboard.get("profile") or {}
    notes = dashboard.get("notes") or []
    return {
        "nickname": profile.get("nickname"), "description": profile.get("description"), "tags": profile.get("tags") or [],
        "recent_notes": [
            {
                "title": note.get("title"), "description": note.get("description"), "hashtags": note.get("hashtags") or [],
                "type": note.get("type"), "like_count": note.get("like_count"), "collect_count": note.get("collect_count"),
                "comment_count": note.get("comment_count"),
            }
            for note in notes[:10]
        ],
    }


def build_input(topic: dict[str, Any], hotspot_analysis: dict[str, Any], dashboard: dict[str, Any] | None) -> dict[str, Any]:
    successful = [note for note in hotspot_analysis.get("notes") or [] if note.get("detail_status") == "success"][:10]
    return {
        "topic": {
            "title": topic.get("title"), "rank": topic.get("trend", {}).get("current_rank"),
            "hot_value": topic.get("trend", {}).get("current_hot_value_raw"),
            "trend": topic.get("trend", {}).get("status"), "category": topic.get("category"),
        },
        "notes": [_note_input(note) for note in successful],
        "account": _account_input(dashboard),
        "sample_scope": {"detail_note_count": len(successful), "statement": "仅基于本次采集的热门笔记样本"},
    }


def input_hash(payload: dict[str, Any]) -> str:
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


SYSTEM_PROMPT = """你是个人小红书创作者的内容研究助手。只根据输入的真实样本分析，不得把样本结论描述成全平台结论。
完成三件事：总结热门内容规律；如果提供账号数据，评估热点与账号匹配；生成恰好 5 个原创创作思路。
不得复制热门笔记原文，不得只改几个字作为新标题，不得大段复述参考文案。学习结构、切入角度和用户需求。
账号数据不存在时 account_match 必须为 null。所有判断应简洁、可执行，严格按给定 JSON Schema 返回。"""


def _response_text(payload: dict[str, Any]) -> str:
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct
    for output in payload.get("output") or []:
        for content in output.get("content") or []:
            if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                return content["text"]
    choices = payload.get("choices") or []
    if choices:
        content = (choices[0].get("message") or {}).get("content")
        if isinstance(content, str):
            return content
    raise RuntimeError("AI 响应中没有可解析的结构化文本")


async def call_model(config: AISettings, payload: dict[str, Any]) -> HotspotAIResult:
    schema = HotspotAIResult.model_json_schema()
    user_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    headers = {"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"}
    if config.provider == "openai":
        url = f"{config.base_url}/responses"
        body = {
            "model": config.model,
            "input": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_text}],
            "text": {"format": {"type": "json_schema", "name": "social_radar_hotspot_analysis", "strict": True, "schema": schema}},
        }
    else:
        url = f"{config.base_url}/chat/completions"
        body = {
            "model": config.model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_text}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "social_radar_hotspot_analysis", "strict": True, "schema": schema}},
        }
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        response = await client.post(url, headers=headers, json=body)
    if response.status_code >= 400:
        request_id = response.headers.get("x-request-id")
        raise RuntimeError(f"AI provider 请求失败：HTTP {response.status_code}" + (f"，request_id={request_id}" if request_id else ""))
    try:
        return HotspotAIResult.model_validate_json(_response_text(response.json()))
    except (ValueError, ValidationError, json.JSONDecodeError) as exc:
        raise RuntimeError("AI analysis failed：Structured JSON 校验失败") from exc


@dataclass
class AITask:
    topic_id: str
    task_id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "PENDING"
    message: str = "AI 分析任务已创建"
    progress: float = 0.0
    cached: bool = False
    error: str | None = None
    created_at: str = field(default_factory=now_iso)
    updated_at: str = field(default_factory=now_iso)

    def public(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id, "topic_id": self.topic_id, "status": self.status,
            "message": self.message, "progress": self.progress, "cached": self.cached,
            "error": self.error, "created_at": self.created_at, "updated_at": self.updated_at,
        }


class AITaskManager:
    def __init__(self) -> None:
        self.tasks: dict[str, AITask] = {}
        self.lock = asyncio.Lock()

    async def create(self, topic_id: str) -> AITask:
        task = AITask(topic_id=topic_id)
        async with self.lock:
            self.tasks[task.task_id] = task
        return task

    async def get(self, task_id: str) -> AITask | None:
        async with self.lock:
            return self.tasks.get(task_id)

    async def update(self, task: AITask, **changes: Any) -> None:
        async with self.lock:
            for key, value in changes.items():
                setattr(task, key, value)
            task.updated_at = now_iso()


ai_tasks = AITaskManager()


def current_context(topic_id: str, dashboard: dict[str, Any] | None) -> tuple[dict[str, Any], str, str | None]:
    topic = store.get_topic(topic_id)
    if not topic:
        raise LookupError("热点不存在")
    analysis = topic.get("analysis")
    if not analysis or not analysis.get("notes"):
        raise RuntimeError("请先完成热点笔记研究，再使用 AI 分析")
    payload = build_input(topic, analysis, dashboard)
    account_name = (payload.get("account") or {}).get("nickname")
    return payload, input_hash(payload), account_name


def cached_for_current_input(topic_id: str, dashboard: dict[str, Any] | None) -> dict[str, Any] | None:
    try:
        _, digest, _ = current_context(topic_id, dashboard)
    except (LookupError, RuntimeError):
        return None
    return store.get_ai_analysis(topic_id, digest)


async def run_ai_task(task: AITask, dashboard: dict[str, Any] | None) -> None:
    try:
        config = settings()
        if config is None:
            raise RuntimeError("AI 分析未配置，请设置 AI_PROVIDER、AI_API_KEY 和 AI_MODEL")
        payload, digest, account_name = await asyncio.to_thread(current_context, task.topic_id, dashboard)
        cached = await asyncio.to_thread(store.get_ai_analysis, task.topic_id, digest)
        if cached:
            await ai_tasks.update(task, status="DONE", message="已读取 AI 分析缓存", progress=1.0, cached=True)
            return
        sample_count = len(payload["notes"])
        await ai_tasks.update(task, status="ANALYZING", message=f"AI 正在分析 {sample_count} 篇热门内容…", progress=0.2)
        result = await call_model(config, payload)
        await ai_tasks.update(task, status="SAVING", message="正在校验并保存 Structured JSON", progress=0.9)
        await asyncio.to_thread(
            store.save_ai_analysis, task.topic_id, provider=config.provider, model=config.model,
            input_hash=digest, account_name=account_name, result=result.model_dump(),
        )
        await ai_tasks.update(task, status="DONE", message="AI 热点分析完成", progress=1.0)
    except Exception as exc:
        await ai_tasks.update(task, status="FAILED", message="AI 分析失败", error=str(exc)[:500])
