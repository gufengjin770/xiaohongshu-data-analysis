from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator


class TaskStatus(StrEnum):
    PENDING = "PENDING"
    CHECKING_LOGIN = "CHECKING_LOGIN"
    WAITING_LOGIN = "WAITING_LOGIN"
    COLLECTING_PROFILE = "COLLECTING_PROFILE"
    COLLECTING_NOTES = "COLLECTING_NOTES"
    COLLECTING_DETAILS = "COLLECTING_DETAILS"
    ANALYZING = "ANALYZING"
    DONE = "DONE"
    FAILED = "FAILED"
    PAUSED_AUTH_REQUIRED = "PAUSED_AUTH_REQUIRED"


class AnalysisRequest(BaseModel):
    profile_url: str = Field(min_length=10, max_length=2048)
    max_notes: int = 20

    @field_validator("profile_url")
    @classmethod
    def validate_profile_url(cls, value: str) -> str:
        value = value.strip()
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        supported = host == "xiaohongshu.com" or host.endswith(".xiaohongshu.com") or host == "xhslink.com" or host.endswith(".xhslink.com") or host == "rednote.com" or host.endswith(".rednote.com")
        if parts.scheme not in {"http", "https"} or not supported:
            raise ValueError("请输入有效的小红书 / RedNote 主页链接")
        return value

    @field_validator("max_notes")
    @classmethod
    def validate_max_notes(cls, value: int) -> int:
        if value not in {10, 20, 40, 60, 100}:
            raise ValueError("max_notes 必须是 10、20、40、60 或 100")
        return value


class TaskPublic(BaseModel):
    task_id: str
    status: TaskStatus
    message: str
    current: int = 0
    total: int = 0
    progress: float = 0
    result: str | None = None
    error_stage: str | None = None
    error: str | None = None
    created_at: str
    updated_at: str


IdeaStatus = Literal["idea", "planned", "creating", "ready", "published", "archived"]
IdeaSourceType = Literal["hotspot", "manual", "ai", "viral_note", "review"]
AssetReadiness = Literal["ready", "partial", "minor", "major", "unknown"]
DifferentiationLevel = Literal["clear", "some", "homogeneous", "unknown"]
ContentProjectStatus = Literal["draft", "editing", "ready", "published", "archived"]


class IdeaBase(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    account_id: str | None = Field(default=None, max_length=128)
    account_nickname: str | None = Field(default=None, max_length=128)
    primary_category: str = Field(default="其他", max_length=40)
    secondary_categories: list[str] = Field(default_factory=list, max_length=12)
    idea_type: str | None = Field(default=None, max_length=40)
    target_audience: str | None = Field(default=None, max_length=1000)
    user_pain_point: str | None = Field(default=None, max_length=2000)
    core_value: str | None = Field(default=None, max_length=2000)
    angle: str | None = Field(default=None, max_length=2000)
    hook: str | None = Field(default=None, max_length=2000)
    outline: list[str] = Field(default_factory=list, max_length=30)
    content_format: str | None = Field(default=None, max_length=40)
    asset_readiness: AssetReadiness = "unknown"
    differentiation_level: DifferentiationLevel = "unknown"
    status: IdeaStatus = "idea"
    priority: str = Field(default="normal", max_length=30)
    notes: str | None = Field(default=None, max_length=5000)


class ManualIdeaRequest(IdeaBase):
    source_type: Literal["manual"] = "manual"


class HotspotIdeaRequest(IdeaBase):
    topic_id: str = Field(min_length=8, max_length=64)
    generated_by_ai: bool = False
    force: bool = False


class IdeaUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    account_id: str | None = Field(default=None, max_length=128)
    account_nickname: str | None = Field(default=None, max_length=128)
    primary_category: str | None = Field(default=None, max_length=40)
    secondary_categories: list[str] | None = Field(default=None, max_length=12)
    idea_type: str | None = Field(default=None, max_length=40)
    target_audience: str | None = Field(default=None, max_length=1000)
    user_pain_point: str | None = Field(default=None, max_length=2000)
    core_value: str | None = Field(default=None, max_length=2000)
    angle: str | None = Field(default=None, max_length=2000)
    hook: str | None = Field(default=None, max_length=2000)
    outline: list[str] | None = Field(default=None, max_length=30)
    content_format: str | None = Field(default=None, max_length=40)
    asset_readiness: AssetReadiness | None = None
    differentiation_level: DifferentiationLevel | None = None
    status: IdeaStatus | None = None
    priority: str | None = Field(default=None, max_length=30)
    notes: str | None = Field(default=None, max_length=5000)
    score_overrides: dict[
        Literal["opportunity", "user_demand", "account_match", "asset_readiness", "differentiation"],
        float | None,
    ] | None = None

    @field_validator("score_overrides")
    @classmethod
    def validate_score_overrides(cls, value: dict[str, float | None] | None) -> dict[str, float | None] | None:
        if value is not None and any(score is not None and not 0 <= score <= 20 for score in value.values()):
            raise ValueError("人工评分必须在 0 到 20 之间")
        return value


class ContentProjectUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=50_000)
    cover_headline: str | None = Field(default=None, max_length=200)
    cover_subheadline: str | None = Field(default=None, max_length=300)
    cover_note: str | None = Field(default=None, max_length=1000)
    hashtags: list[str] | None = Field(default=None, max_length=30)
    title_style: Literal["真实体验", "干货教程", "清单", "实测", "避坑", "观点"] | None = None
    status: ContentProjectStatus | None = None

    @field_validator("hashtags")
    @classmethod
    def normalize_hashtags(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned: list[str] = []
        for item in value:
            tag = item.strip().lstrip("#").strip()
            if tag and tag not in cleaned:
                cleaned.append(tag[:60])
        return cleaned


class ContentGenerationRequest(BaseModel):
    title_style: Literal["真实体验", "干货教程", "清单", "实测", "避坑", "观点"] | None = None


class PublicationCreateRequest(BaseModel):
    content_project_id: str = Field(min_length=8, max_length=64)
    published_url: str = Field(min_length=10, max_length=2048)
    published_at: datetime
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("published_url")
    @classmethod
    def validate_published_url(cls, value: str) -> str:
        value = value.strip()
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        supported = (
            host == "xiaohongshu.com" or host.endswith(".xiaohongshu.com")
            or host == "rednote.com" or host.endswith(".rednote.com")
        )
        if parts.scheme not in {"http", "https"} or not supported:
            raise ValueError("请输入有效的 xiaohongshu.com 或 rednote.com 作品链接")
        return value


class ManualMetricSnapshotRequest(BaseModel):
    like_count: int | None = Field(default=None, ge=0)
    collect_count: int | None = Field(default=None, ge=0)
    comment_count: int | None = Field(default=None, ge=0)
    share_count: int | None = Field(default=None, ge=0)
    collected_at: datetime | None = None

    @model_validator(mode="after")
    def require_metric(self) -> "ManualMetricSnapshotRequest":
        if all(getattr(self, key) is None for key in ("like_count", "collect_count", "comment_count", "share_count")):
            raise ValueError("至少填写一项互动数据")
        return self


class NextIdeaRequest(BaseModel):
    review_id: str = Field(min_length=8, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    primary_category: str | None = Field(default=None, max_length=40)
    target_audience: str | None = Field(default=None, max_length=1000)
    user_pain_point: str | None = Field(default=None, max_length=2000)
    core_value: str | None = Field(default=None, max_length=2000)
    angle: str | None = Field(default=None, max_length=2000)
    hook: str | None = Field(default=None, max_length=2000)
    outline: list[str] = Field(default_factory=list, max_length=30)
    content_format: str | None = Field(default=None, max_length=40)
    asset_readiness: AssetReadiness = "unknown"
    differentiation_level: DifferentiationLevel = "unknown"
    notes: str | None = Field(default=None, max_length=5000)
