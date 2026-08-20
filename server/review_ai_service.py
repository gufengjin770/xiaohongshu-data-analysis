from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .ai_service import AISettings, _response_text, settings
from .hotboard_service import store as hotboard_store
from .metric_service import MetricSnapshotStore, snapshots
from .publication_service import PublicationStore, publications
from .review_service import LEVELS, ReviewStore, reviews


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Finding(StrictModel):
    finding: str
    evidence: str


class NextIdea(StrictModel):
    title: str
    angle: str
    reason: str


class AIReviewResult(StrictModel):
    summary: str
    replicate_recommendation: Literal["strong", "yes", "observe", "no"]
    strengths: list[Finding]
    weaknesses: list[Finding]
    possible_success_factors: list[str]
    uncertain_factors: list[str]
    next_actions: list[str]
    next_idea: NextIdea


SYSTEM_PROMPT = """你是小红书内容数据复盘助手。只依据输入中的真实数据和规则结论回答。
任何表现判断必须明确引用输入数据；不得编造曝光、阅读、涨粉或其他未提供指标。
相关性不能描述成因果；无法从数据确认的因素必须放入 uncertain_factors。
数据结论和可能解释必须分开。严格按 JSON Schema 返回，不输出 Markdown。"""


def build_review_context(publication: dict[str, Any], rule: dict[str, Any], dashboard: dict[str, Any] | None, history: list[dict[str, Any]]) -> dict[str, Any]:
    project = publication.get("project") or {}
    idea = publication.get("idea") or {}
    profile = (dashboard or {}).get("profile") or {}
    topic_id = idea.get("source_topic_id")
    topic_ai = hotboard_store.get_ai_analysis(topic_id) if topic_id else None
    recent = []
    for note in ((dashboard or {}).get("notes") or [])[:10]:
        recent.append({key: note.get(key) for key in ("title", "type", "like_count", "collect_count", "comment_count", "share_count", "interaction_count")})
    return {
        "account": {"nickname": profile.get("nickname"), "description": profile.get("description"), "tags": profile.get("tags") or []},
        "recent_notes_summary": recent,
        "publication": {
            "title": project.get("title"), "body": project.get("body"), "hashtags": project.get("hashtags") or [],
            "content_type": publication.get("observed_content_type"), "published_at": publication.get("published_at"),
        },
        "idea_brief": {key: idea.get(key) for key in ("title", "target_audience", "user_pain_point", "core_value", "angle", "hook", "outline", "scores", "total_score")},
        "hotspot": {
            "title": idea.get("source_topic_title"), "rank_at_idea_creation": idea.get("rank_at_creation"),
            "hot_value_at_idea_creation": idea.get("hot_value_at_creation"), "trend_at_idea_creation": idea.get("trend_at_creation"),
            "research_summary": ((topic_ai or {}).get("result") or {}).get("hotspot"),
        } if topic_id else None,
        "metric_snapshots": history,
        "rule_review": {
            "replicate_score": rule.get("replicate_score"), "review_completeness": rule.get("review_completeness"),
            "strengths": rule.get("strengths"), "weaknesses": rule.get("weaknesses"),
            "evidence": rule.get("evidence"), "comparisons": rule.get("comparisons"),
        },
    }


async def _call(config: AISettings, context: dict[str, Any]) -> AIReviewResult:
    schema = AIReviewResult.model_json_schema()
    user_text = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
    headers = {"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"}
    if config.provider == "openai":
        url = f"{config.base_url}/responses"
        body = {
            "model": config.model,
            "input": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_text}],
            "text": {"format": {"type": "json_schema", "name": "publication_review", "strict": True, "schema": schema}},
        }
    else:
        url = f"{config.base_url}/chat/completions"
        body = {
            "model": config.model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_text}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "publication_review", "strict": True, "schema": schema}},
        }
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        response = await client.post(url, headers=headers, json=body)
    if response.status_code >= 400:
        raise RuntimeError(f"AI provider 请求失败：HTTP {response.status_code}")
    try:
        return AIReviewResult.model_validate_json(_response_text(response.json()))
    except (ValueError, ValidationError, json.JSONDecodeError) as exc:
        raise RuntimeError("AI 复盘 Structured JSON 校验失败") from exc


async def generate_ai_review(
    publication_id: str, dashboard: dict[str, Any] | None, *, publication_store: PublicationStore = publications,
    snapshot_store: MetricSnapshotStore = snapshots, review_store: ReviewStore = reviews,
) -> dict[str, Any]:
    publication = publication_store.get(publication_id)
    if not publication:
        raise LookupError("未找到该发布记录")
    rule = review_store.latest(publication_id, "rule") or review_store.create_rule(publication_id, dashboard)
    history = snapshot_store.list(publication_id)
    context = build_review_context(publication, rule, dashboard, history)
    input_hash = hashlib.sha256(json.dumps(context, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    cached = review_store.by_hash(publication_id, "ai", input_hash)
    if cached:
        cached["cached"] = True
        return cached
    config = settings()
    if config is None:
        raise RuntimeError("AI 未配置，请设置 AI_PROVIDER、AI_API_KEY 和 AI_MODEL")
    result = await _call(config, context)
    recommendation_score = {"strong": 5, "yes": 4, "observe": 3, "no": 1}[result.replicate_recommendation]
    payload = result.model_dump()
    payload.update({
        "replicate_score": recommendation_score, "replicate_level": LEVELS[recommendation_score],
        "review_completeness": rule.get("review_completeness", 0),
        "evidence": [item.evidence for item in result.strengths + result.weaknesses],
        "comparisons": rule.get("comparisons") or {},
    })
    saved = review_store.save(publication_id, "ai", input_hash, payload, provider=config.provider, model=config.model)
    saved["cached"] = False
    return saved
