from __future__ import annotations

import json
from typing import Any, Literal, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .ai_service import AISettings, _response_text, settings
from .content_service import ContentProjectStore, projects
from .hotboard_service import store as hotboard_store


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TitleSuggestion(StrictModel):
    text: str
    style: str
    reason: str


class TitlesResult(StrictModel):
    titles: list[TitleSuggestion] = Field(min_length=5, max_length=5)


class BodyResult(StrictModel):
    body: str


class CoverSuggestion(StrictModel):
    headline: str
    subheadline: str
    visual_note: str


class CoversResult(StrictModel):
    cover_texts: list[CoverSuggestion] = Field(min_length=3, max_length=3)


class HashtagSuggestion(StrictModel):
    tag: str
    category: Literal["核心主题", "热点相关", "垂直赛道", "长尾标签"]


class HashtagsResult(StrictModel):
    hashtags: list[HashtagSuggestion] = Field(min_length=5, max_length=10)


ResultModel = TypeVar("ResultModel", bound=StrictModel)

SYSTEM_PROMPT = """你是个人小红书创作者的内容创作助手。只使用输入中的账号、选题 Brief 和压缩研究信号，生成原创、可人工编辑的内容。
只学习参考内容的母题、结构、需求、标题模式和 Hook 模式。禁止复制原始标题或正文，禁止大段改写，禁止只做同义词替换，禁止复用其他创作者的个人经历。
不得捏造用户未提供的经历，例如“我用了三个月”“我朋友亲测”“昨天我去了”。需要第一人称事实但没有依据时，使用中性表达或标记“【请补充真实经历】”。
严格按给定 JSON Schema 返回，不要输出 Markdown 包裹。"""


def _account_context(dashboard: dict[str, Any] | None) -> dict[str, Any] | None:
    if not dashboard:
        return None
    profile = dashboard.get("profile") or {}
    return {
        "nickname": profile.get("nickname"), "description": profile.get("description"), "tags": profile.get("tags") or [],
        "recent_title_patterns": [note.get("title") for note in (dashboard.get("notes") or [])[:8] if note.get("title")],
    }


def build_content_context(project: dict[str, Any], dashboard: dict[str, Any] | None, generation_type: str, title_style: str | None = None) -> dict[str, Any]:
    idea = project.get("idea") or {}
    topic_id = idea.get("source_topic_id")
    topic_ai = hotboard_store.get_ai_analysis(topic_id) if topic_id else None
    hotspot_patterns = ((topic_ai or {}).get("result") or {}).get("hotspot")
    analysis = hotboard_store.get_analysis(topic_id) if topic_id else None
    sample_titles = []
    for note in sorted((analysis or {}).get("notes") or [], key=lambda item: item.get("interaction_count") or item.get("like_count") or 0, reverse=True)[:5]:
        sample_titles.append({
            "title": note.get("title"), "like_count": note.get("like_count"),
            "collect_count": note.get("collect_count"), "comment_count": note.get("comment_count"),
        })
    return {
        "generation_type": generation_type,
        "platform": "xiaohongshu",
        "title_style": title_style or project.get("title_style"),
        "current_content": {"title": project.get("title"), "body": project.get("body")},
        "idea_brief": {
            "title": idea.get("title"), "target_audience": idea.get("target_audience"),
            "user_pain_point": idea.get("user_pain_point"), "core_value": idea.get("core_value"),
            "angle": idea.get("angle"), "hook": idea.get("hook"), "outline": idea.get("outline") or [],
            "source_topic": idea.get("source_topic_title"), "scores": idea.get("scores"),
        },
        "account": _account_context(dashboard),
        "research_summary": hotspot_patterns,
        "reference_samples": sample_titles,
        "reference_rule": "样本只用于理解母题、结构和需求，禁止复制标题、正文或个人经历。",
    }


async def _call(config: AISettings, context: dict[str, Any], model_type: type[ResultModel], schema_name: str) -> ResultModel:
    schema = model_type.model_json_schema()
    user_text = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    headers = {"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"}
    if config.provider == "openai":
        url = f"{config.base_url}/responses"
        body = {
            "model": config.model,
            "input": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_text}],
            "text": {"format": {"type": "json_schema", "name": schema_name, "strict": True, "schema": schema}},
        }
    else:
        url = f"{config.base_url}/chat/completions"
        body = {
            "model": config.model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_text}],
            "response_format": {"type": "json_schema", "json_schema": {"name": schema_name, "strict": True, "schema": schema}},
        }
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        response = await client.post(url, headers=headers, json=body)
    if response.status_code >= 400:
        request_id = response.headers.get("x-request-id")
        raise RuntimeError(f"AI provider 请求失败：HTTP {response.status_code}" + (f"，request_id={request_id}" if request_id else ""))
    try:
        return model_type.model_validate_json(_response_text(response.json()))
    except (ValueError, ValidationError, json.JSONDecodeError) as exc:
        raise RuntimeError("内容生成失败：Structured JSON 校验失败") from exc


async def generate_content(
    project_id: str, generation_type: Literal["titles", "body", "cover", "hashtags"],
    dashboard: dict[str, Any] | None, title_style: str | None = None,
    project_store: ContentProjectStore = projects,
) -> dict[str, Any]:
    project = project_store.get(project_id)
    if not project:
        raise LookupError("未找到该内容项目")
    config = settings()
    if config is None:
        raise RuntimeError("AI 未配置，请设置 AI_PROVIDER、AI_API_KEY 和 AI_MODEL")
    model_map: dict[str, tuple[type[StrictModel], str]] = {
        "titles": (TitlesResult, "content_title_suggestions"),
        "body": (BodyResult, "content_body_draft"),
        "cover": (CoversResult, "content_cover_suggestions"),
        "hashtags": (HashtagsResult, "content_hashtag_suggestions"),
    }
    model_type, schema_name = model_map[generation_type]
    context = build_content_context(project, dashboard, generation_type, title_style)
    try:
        result = await _call(config, context, model_type, schema_name)
        project_store.record_generation(project_id, generation_type, config.provider, config.model, success=True)
        return result.model_dump()
    except Exception as exc:
        project_store.record_generation(project_id, generation_type, config.provider, config.model, success=False, error=str(exc))
        raise
