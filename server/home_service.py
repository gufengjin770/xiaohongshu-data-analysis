from __future__ import annotations

from typing import Any

from .content_service import ContentProjectStore, projects
from .hotboard_service import HotboardStore, store as hotboard_store
from .idea_service import ContentIdeaStore, ideas
from .publication_service import PublicationStore, publications


def _score_reason(idea: dict[str, Any]) -> list[str]:
    labels = {"opportunity": "热点机会", "user_demand": "用户需求", "account_match": "账号匹配", "asset_readiness": "素材准备", "differentiation": "差异化"}
    ranked = sorted(((key, value) for key, value in idea.get("scores", {}).items() if value is not None), key=lambda pair: pair[1], reverse=True)[:3]
    return [f"{labels[key]} {value:g}/20" for key, value in ranked]


def build_home_dashboard(
    dashboard: dict[str, Any] | None, *, idea_store: ContentIdeaStore = ideas,
    project_store: ContentProjectStore = projects, topic_store: HotboardStore = hotboard_store,
    publication_store: PublicationStore = publications,
) -> dict[str, Any]:
    latest = topic_store.latest_batch()
    hotboard = topic_store.build_response(int(latest["id"]), cached=True) if latest else {"items": [], "source_update_time": None, "fetched_at": None}
    idea_payload = idea_store.list(sort="total_score")
    idea_items = [item for item in idea_payload["items"] if item["status"] != "archived"]
    project_items = [item for item in project_store.list() if item["status"] != "archived"]
    publication_items = publication_store.list()
    pending_reviews = [item for item in publication_items if item.get("latest_snapshot") and not item.get("rule_review")]
    unresearched_rising = [item for item in hotboard["items"] if item["trend"]["status"] in {"fast_rising", "rising"} and not item["has_analysis"]]
    active_ideas = [item for item in idea_items if item["status"] in {"idea", "planned", "creating"}]

    priorities: list[dict[str, Any]] = []
    unstarted = [item for item in idea_items if item["status"] in {"idea", "planned"} and not item.get("has_content_project")]
    for idea in unstarted:
        priorities.append({
            "type": "idea", "id": idea["id"], "title": f"开始创作：{idea['title']}",
            "subtitle": f"选题评分 {idea['total_score'] if idea['total_score'] is not None else '待补充'}",
            "why": _score_reason(idea), "href": f"/content-create?idea_id={idea['id']}", "action": "开始创作",
        })
    for topic in unresearched_rising:
        trend_label = "快速上升" if topic["trend"]["status"] == "fast_rising" else "正在上升"
        priorities.append({
            "type": "hotspot", "id": topic["id"], "title": f"研究「{topic['title']}」热点",
            "subtitle": f"{trend_label} · 当前 #{topic['rank']}",
            "why": [f"真实热榜排名 #{topic['rank']}", f"当前热度 {topic['hot_value'] or '未提供'}", "尚未进行热点研究"],
            "href": f"/hot-radar?topic_id={topic['id']}", "action": "研究热点",
        })
    for project in project_items:
        if project["status"] not in {"draft", "editing"}:
            continue
        idea = project.get("idea") or {}
        priorities.append({
            "type": "project", "id": project["id"], "title": f"继续创作：{idea.get('title') or project['title']}",
            "subtitle": f"内容准备度 {round(project['content_completeness'] * 100)}%",
            "why": ["已有本机草稿", f"当前状态：{'编辑中' if project['status'] == 'editing' else '草稿'}"],
            "href": f"/content-create?idea_id={project['idea_id']}", "action": "继续创作",
        })
    for publication in pending_reviews:
        snapshot = publication.get("latest_snapshot") or {}
        project = publication.get("project") or {}
        priorities.append({
            "type": "review", "id": publication["id"], "title": f"复盘已发布内容：{project.get('title') or '未命名作品'}",
            "subtitle": f"总互动 {snapshot.get('total_engagement') if snapshot.get('total_engagement') is not None else '数据不完整'}",
            "why": ["已经有作品数据快照", "尚未生成规则复盘", f"数据完整度 {round((snapshot.get('engagement_completeness') or 0) * 100)}%"],
            "href": f"/data-review?publication_id={publication['id']}", "action": "去复盘",
        })

    profile = (dashboard or {}).get("profile") or {}
    overview = (dashboard or {}).get("overview") or {}
    account = None
    if profile.get("user_id"):
        account = {
            "user_id": profile.get("user_id"), "nickname": profile.get("nickname"),
            "avatar_url": profile.get("avatar_url"), "generated_at": (dashboard or {}).get("meta", {}).get("generated_at"),
            "sample_note_count": (dashboard or {}).get("meta", {}).get("sample_note_count", 0),
            "interaction_total": overview.get("interaction_total"),
        }
    trending = [item for item in hotboard["items"] if item["trend"]["status"] in {"fast_rising", "rising"}][:5]
    return {
        "account": account,
        "overview": {
            "pending_hotspots": len(unresearched_rising),
            "pending_ideas": sum(item["status"] in {"idea", "planned"} for item in idea_items),
            "creating": sum(item["status"] in {"draft", "editing"} for item in project_items),
            "pending_review": len(pending_reviews),
        },
        "today_priorities": priorities[:3],
        "trending_hotspots": trending,
        "priority_ideas": sorted(active_ideas, key=lambda item: item.get("total_score") or -1, reverse=True)[:3],
        "source": {"hotboard_fetched_at": hotboard.get("fetched_at"), "account_available": account is not None},
    }
