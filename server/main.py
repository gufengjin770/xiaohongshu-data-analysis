from __future__ import annotations

import asyncio
import importlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from analytics.engine import run_analytics

from .ai_service import ai_tasks, cached_for_current_input, current_context, public_ai_status, run_ai_task, settings as ai_settings
from .collector_service import run_collection
from .content_ai_service import generate_content
from .content_service import projects
from .home_service import build_home_dashboard
from .hotboard_service import get_hotboard, store
from .hotspot_service import hotspot_tasks, run_hotspot_collection
from .idea_service import DuplicateIdeaError, ideas
from .metric_service import publication_tasks, run_publication_collection, snapshots
from .publication_service import publications
from .review_ai_service import generate_ai_review
from .review_service import reviews
from .schemas import AnalysisRequest, ContentGenerationRequest, ContentProjectUpdateRequest, HotspotIdeaRequest, IdeaUpdateRequest, ManualIdeaRequest, ManualMetricSnapshotRequest, NextIdeaRequest, PublicationCreateRequest, TaskPublic
from .task_manager import tasks

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")

app = FastAPI(title="RedNote Social Radar", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _latest(pattern: str) -> Path | None:
    files = list(OUTPUT_DIR.glob(pattern))
    return max(files, key=lambda path: path.stat().st_mtime_ns) if files else None


def _latest_valid_raw() -> Path | None:
    """Return the newest completed collection without deleting failed raws."""
    for path in sorted(OUTPUT_DIR.glob("profile_*.json"), key=lambda item: item.stat().st_mtime_ns, reverse=True):
        try:
            if _read_json(path).get("notes"):
                return path
        except (OSError, ValueError):
            continue
    return None


def _latest_valid_dashboard() -> Path | None:
    for path in sorted(OUTPUT_DIR.glob("dashboard_*.json"), key=lambda item: item.stat().st_mtime_ns, reverse=True):
        try:
            if _read_json(path).get("notes"):
                return path
        except (OSError, ValueError):
            continue
    return None


def ensure_latest_dashboard() -> Path:
    raw = _latest_valid_raw()
    dashboard = _latest_valid_dashboard()
    if raw is None and dashboard is None:
        raise HTTPException(404, "output/ 中尚无采集数据")
    if raw is not None and (dashboard is None or raw.stat().st_mtime_ns > dashboard.stat().st_mtime_ns):
        _, dashboard = run_analytics(raw, OUTPUT_DIR)
    assert dashboard is not None
    return dashboard


def optional_latest_dashboard() -> dict | None:
    try:
        return _read_json(ensure_latest_dashboard())
    except HTTPException:
        return None


def _idea_or_404(idea_id: str) -> dict:
    idea = ideas.get(idea_id)
    if idea is None:
        raise HTTPException(404, "未找到该选题")
    return idea


def _project_or_404(project_id: str) -> dict:
    project = projects.get(project_id)
    if project is None:
        raise HTTPException(404, "未找到该内容项目")
    project["ai"] = public_ai_status()
    return project


def _publication_or_404(publication_id: str) -> dict:
    publication = publications.get(publication_id)
    if publication is None:
        raise HTTPException(404, "未找到该发布记录")
    return publication


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "social-radar"}


@app.get("/api/home")
def home_dashboard() -> dict:
    result = build_home_dashboard(optional_latest_dashboard())
    result["ai"] = public_ai_status()
    return result


@app.get("/api/dashboard/latest")
def latest_dashboard() -> dict:
    return _read_json(ensure_latest_dashboard())


@app.get("/api/dashboard/{analysis_id}")
def dashboard_by_id(analysis_id: str) -> dict:
    if not SAFE_ID.fullmatch(analysis_id):
        raise HTTPException(400, "无效的 analysis_id")
    path = OUTPUT_DIR / f"dashboard_{analysis_id}.json"
    if not path.is_file():
        raise HTTPException(404, "未找到该分析结果")
    return _read_json(path)


@app.get("/api/notes/{note_id}")
def note_detail(note_id: str) -> dict:
    dashboard = _read_json(ensure_latest_dashboard())
    for note in dashboard.get("notes", []):
        if note.get("note_id") == note_id:
            return note
    raise HTTPException(404, "未找到该作品")


@app.post("/api/analysis", response_model=TaskPublic, status_code=202)
async def create_analysis(request: AnalysisRequest) -> dict:
    task = await tasks.create(request.profile_url, request.max_notes)
    asyncio.create_task(run_collection(tasks, task))
    return task.public()


@app.get("/api/tasks/{task_id}", response_model=TaskPublic)
async def task_status(task_id: str) -> dict:
    task = await tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "未找到该任务")
    return task.public()


@app.get("/api/hotboard/xiaohongshu")
async def xiaohongshu_hotboard(refresh: bool = False) -> dict:
    try:
        result = await asyncio.to_thread(get_hotboard, refresh)
        result["ai"] = public_ai_status()
        return result
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/hotboard/xiaohongshu/topics/{topic_id}")
async def hotboard_topic(topic_id: str) -> dict:
    if not SAFE_ID.fullmatch(topic_id):
        raise HTTPException(400, "无效的热点 ID")
    topic = await asyncio.to_thread(store.get_topic, topic_id)
    if topic is None:
        raise HTTPException(404, "未找到该热点")
    topic["ai"] = public_ai_status()
    return topic


@app.get("/api/hotboard/xiaohongshu/trends")
async def xiaohongshu_trends() -> dict:
    result = await asyncio.to_thread(get_hotboard, False)
    return {
        "source_update_time": result["source_update_time"], "fetched_at": result["fetched_at"],
        "snapshot_count": result["overview"]["historical_snapshots"],
        "status_counts": result["overview"]["trend_status_counts"],
        "trend_focus": result["trend_focus"],
        "items": [{"id": item["id"], "title": item["title"], "trend": item["trend"]} for item in result["items"]],
    }


@app.post("/api/hotspots/{topic_id}/analysis", status_code=202)
async def start_hotspot_analysis(topic_id: str) -> dict:
    if not SAFE_ID.fullmatch(topic_id):
        raise HTTPException(400, "无效的热点 ID")
    topic = await asyncio.to_thread(store.get_topic, topic_id)
    if topic is None or not topic.get("url"):
        raise HTTPException(404, "热点不存在或没有可用搜索链接")
    task = await hotspot_tasks.create(topic)
    asyncio.create_task(run_hotspot_collection(task))
    return task.public()


@app.get("/api/hotspots/tasks/{task_id}")
async def hotspot_task_status(task_id: str) -> dict:
    task = await hotspot_tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "未找到该热点研究任务")
    return task.public()


@app.get("/api/hotspots/{topic_id}/analysis")
async def hotspot_analysis(topic_id: str) -> dict:
    result = await asyncio.to_thread(store.get_analysis, topic_id)
    if result is None:
        raise HTTPException(404, "该热点尚未进行深度研究")
    return result


@app.post("/api/hotspots/{topic_id}/ai-analysis", status_code=202)
async def start_hotspot_ai_analysis(topic_id: str) -> dict:
    if not SAFE_ID.fullmatch(topic_id):
        raise HTTPException(400, "无效的热点 ID")
    if ai_settings() is None:
        raise HTTPException(409, "AI 分析未配置，请设置 AI_PROVIDER、AI_API_KEY 和 AI_MODEL")
    dashboard = await asyncio.to_thread(optional_latest_dashboard)
    try:
        await asyncio.to_thread(current_context, topic_id, dashboard)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    task = await ai_tasks.create(topic_id)
    asyncio.create_task(run_ai_task(task, dashboard))
    return task.public()


@app.get("/api/hotspots/ai-tasks/{task_id}")
async def hotspot_ai_task(task_id: str) -> dict:
    task = await ai_tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "未找到该 AI 分析任务")
    return task.public()


@app.get("/api/hotspots/{topic_id}/ai-analysis")
async def hotspot_ai_analysis(topic_id: str) -> dict:
    if not SAFE_ID.fullmatch(topic_id):
        raise HTTPException(400, "无效的热点 ID")
    dashboard = await asyncio.to_thread(optional_latest_dashboard)
    status = public_ai_status()
    try:
        payload, _, account_name = await asyncio.to_thread(current_context, topic_id, dashboard)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except RuntimeError:
        return {**status, "status": "not_analyzed", "analysis": None, "sample_note_count": 0, "account_name": None}
    cached = await asyncio.to_thread(cached_for_current_input, topic_id, dashboard)
    if cached:
        return {
            **status, "status": "done", "analysis": cached["result"], "cached": True,
            "created_at": cached["created_at"], "provider": cached["provider"], "model": cached["model"],
            "sample_note_count": len(payload["notes"]), "account_name": cached.get("account_name"),
        }
    return {
        **status, "status": "ready" if status["configured"] else "not_configured", "analysis": None,
        "cached": False, "sample_note_count": len(payload["notes"]), "account_name": account_name,
    }


@app.get("/api/ideas")
def list_ideas(
    search: str | None = Query(default=None, max_length=200),
    source_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    category: str | None = Query(default=None),
    sort: str = Query(default="total_score"),
) -> dict:
    return ideas.list(search=search, source_type=source_type, status=status, category=category, sort=sort)


@app.post("/api/ideas", status_code=201)
def create_manual_idea(request: ManualIdeaRequest) -> dict:
    return ideas.create(request.model_dump(), optional_latest_dashboard())


@app.post("/api/ideas/from-hotspot", status_code=201)
def create_hotspot_idea(request: HotspotIdeaRequest) -> dict:
    payload = request.model_dump(exclude={"topic_id", "force"})
    try:
        return ideas.create(payload, optional_latest_dashboard(), topic_id=request.topic_id, force=request.force)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DuplicateIdeaError as exc:
        raise HTTPException(409, {"code": "duplicate_idea", "message": str(exc), "existing": exc.existing}) from exc


@app.get("/api/ideas/{idea_id}/history")
def idea_score_history(idea_id: str) -> dict:
    _idea_or_404(idea_id)
    return {"items": ideas.history(idea_id)}


@app.get("/api/ideas/{idea_id}")
def idea_detail(idea_id: str) -> dict:
    return _idea_or_404(idea_id)


@app.patch("/api/ideas/{idea_id}")
def update_idea(idea_id: str, request: IdeaUpdateRequest) -> dict:
    updated = ideas.update(idea_id, request.model_dump(exclude_unset=True), optional_latest_dashboard())
    if updated is None:
        raise HTTPException(404, "未找到该选题")
    return updated


@app.post("/api/ideas/{idea_id}/score")
def recalculate_idea_score(idea_id: str) -> dict:
    result = ideas.recalculate(idea_id, optional_latest_dashboard())
    if result is None:
        raise HTTPException(404, "未找到该选题")
    return result


@app.delete("/api/ideas/{idea_id}", status_code=204)
def delete_idea(idea_id: str) -> Response:
    if not ideas.delete(idea_id):
        raise HTTPException(404, "未找到该选题")
    return Response(status_code=204)


@app.get("/api/content-projects")
def list_content_projects() -> dict:
    return {"items": projects.list(), "ai": public_ai_status()}


@app.get("/api/content-projects/by-idea/{idea_id}")
def content_project_by_idea(idea_id: str) -> dict:
    project = projects.get_by_idea(idea_id)
    if project is None:
        raise HTTPException(404, "该选题尚未创建内容草稿")
    project["ai"] = public_ai_status()
    return project


@app.post("/api/content-projects/from-idea/{idea_id}")
def create_content_project_from_idea(idea_id: str) -> dict:
    try:
        project, created = projects.get_or_create_from_idea(idea_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    project["created"] = created
    project["ai"] = public_ai_status()
    return project


@app.get("/api/content-projects/{project_id}")
def content_project_detail(project_id: str) -> dict:
    return _project_or_404(project_id)


@app.patch("/api/content-projects/{project_id}")
def update_content_project(project_id: str, request: ContentProjectUpdateRequest) -> dict:
    try:
        project = projects.update(project_id, request.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if project is None:
        raise HTTPException(404, "未找到该内容项目")
    project["ai"] = public_ai_status()
    return project


async def _generate_project_content(project_id: str, generation_type: str, request: ContentGenerationRequest) -> dict:
    try:
        return await generate_content(project_id, generation_type, optional_latest_dashboard(), request.title_style)  # type: ignore[arg-type]
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/content-projects/{project_id}/generate-titles")
async def generate_project_titles(project_id: str, request: ContentGenerationRequest) -> dict:
    return await _generate_project_content(project_id, "titles", request)


@app.post("/api/content-projects/{project_id}/generate-body")
async def generate_project_body(project_id: str, request: ContentGenerationRequest) -> dict:
    return await _generate_project_content(project_id, "body", request)


@app.post("/api/content-projects/{project_id}/generate-cover")
async def generate_project_cover(project_id: str, request: ContentGenerationRequest) -> dict:
    return await _generate_project_content(project_id, "cover", request)


@app.post("/api/content-projects/{project_id}/generate-hashtags")
async def generate_project_hashtags(project_id: str, request: ContentGenerationRequest) -> dict:
    return await _generate_project_content(project_id, "hashtags", request)


@app.post("/api/publications", status_code=201)
def create_publication(request: PublicationCreateRequest) -> dict:
    payload = request.model_dump(mode="json")
    try:
        publication, created = publications.create(**payload)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    publication["created"] = created
    return publication


@app.get("/api/publications")
def list_publications() -> dict:
    items = publications.list()
    week_start = datetime.now(timezone.utc) - timedelta(days=7)
    def in_week(item: dict) -> bool:
        try:
            return datetime.fromisoformat(item["published_at"].replace("Z", "+00:00")).astimezone(timezone.utc) >= week_start
        except (ValueError, TypeError, AttributeError):
            return False
    return {
        "items": items,
        "overview": {
            "published": len(items),
            "pending_review": sum(item["review_status"] == "pending" for item in items),
            "worth_replicating": sum((item.get("rule_review") or {}).get("replicate_score", 0) >= 4 for item in items),
            "published_this_week": sum(in_week(item) for item in items),
        },
        "accounts": sorted({item["idea"].get("account_nickname") for item in items if item.get("idea") and item["idea"].get("account_nickname")}),
        "ai": public_ai_status(),
    }


@app.get("/api/publications/{publication_id}")
def publication_detail(publication_id: str) -> dict:
    publication = _publication_or_404(publication_id)
    publication["snapshots"] = snapshots.list(publication_id)
    publication["reviews"] = {
        "rule": reviews.latest(publication_id, "rule"),
        "ai": reviews.latest(publication_id, "ai"),
    }
    publication["ai"] = public_ai_status()
    return publication


@app.post("/api/publications/{publication_id}/collect", status_code=202)
async def collect_publication_metrics(publication_id: str) -> dict:
    _publication_or_404(publication_id)
    task = await publication_tasks.create(publication_id)
    asyncio.create_task(run_publication_collection(task))
    return task.public()


@app.get("/api/publications/collection-tasks/{task_id}")
async def publication_collection_task(task_id: str) -> dict:
    task = await publication_tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "未找到该数据更新任务")
    return task.public()


@app.get("/api/publications/{publication_id}/snapshots")
def publication_snapshots(publication_id: str) -> dict:
    _publication_or_404(publication_id)
    return {"items": snapshots.list(publication_id)}


@app.post("/api/publications/{publication_id}/snapshots", status_code=201)
def create_manual_snapshot(publication_id: str, request: ManualMetricSnapshotRequest) -> dict:
    _publication_or_404(publication_id)
    payload = request.model_dump(mode="json")
    collected_at = payload.pop("collected_at", None)
    try:
        return snapshots.append(publication_id, payload, source="manual", collected_at=collected_at)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.get("/api/publications/{publication_id}/review")
def publication_review(publication_id: str) -> dict:
    _publication_or_404(publication_id)
    return {
        "rule": reviews.latest(publication_id, "rule"),
        "ai": reviews.latest(publication_id, "ai"),
        "ai_status": public_ai_status(),
    }


@app.post("/api/publications/{publication_id}/review")
def create_publication_review(publication_id: str) -> dict:
    _publication_or_404(publication_id)
    try:
        return reviews.create_rule(publication_id, optional_latest_dashboard())
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/publications/{publication_id}/ai-review")
async def create_publication_ai_review(publication_id: str) -> dict:
    _publication_or_404(publication_id)
    try:
        return await generate_ai_review(
            publication_id, optional_latest_dashboard(), publication_store=publications,
            snapshot_store=snapshots, review_store=reviews,
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/publications/{publication_id}/next-idea", status_code=201)
def create_next_idea(publication_id: str, request: NextIdeaRequest) -> dict:
    payload = request.model_dump()
    review_id = payload.pop("review_id")
    try:
        return reviews.create_next_idea(publication_id, review_id, payload, optional_latest_dashboard())
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/")
def root() -> RedirectResponse:
    return RedirectResponse("/social-radar")


@app.get("/social-radar")
@app.get("/social-radar/{rest:path}")
@app.get("/account-audit")
@app.get("/account-audit/{rest:path}")
@app.get("/hot-radar")
@app.get("/hot-radar/{rest:path}")
@app.get("/ideas")
@app.get("/ideas/{rest:path}")
@app.get("/content-create")
@app.get("/content-create/{rest:path}")
@app.get("/home")
@app.get("/data-review")
def social_radar(rest: str = ""):
    index = FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise HTTPException(503, "前端尚未构建，请运行 frontend 目录中的 npm run build")
    return FileResponse(index)


def run() -> None:
    # ``selectors.py`` belongs to the collector but shares a name with a
    # standard-library module used by uvicorn/socketserver. Temporarily remove
    # the project root while importing uvicorn, then restore it for app import.
    original_path = sys.path[:]
    try:
        sys.path[:] = [entry for entry in sys.path if Path(entry or ".").resolve() != PROJECT_ROOT]
        uvicorn = importlib.import_module("uvicorn")
    finally:
        sys.path[:] = original_path
    uvicorn.run("server.main:app", host="127.0.0.1", port=8789, reload=False)


if __name__ == "__main__":
    run()
