"""Normalized, collector-independent analytics input models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(slots=True)
class NormalizedComment:
    comment_id: str | None = None
    author: str | None = None
    content: str | None = None
    date_display: str | None = None
    location: str | None = None
    like_count: int | None = None
    reply_count: int | None = None


@dataclass(slots=True)
class NormalizedNote:
    note_id: str | None = None
    canonical_url: str | None = None
    cover_url: str | None = None
    type: str = "unknown"
    title: str | None = None
    description: str | None = None
    hashtags: list[str] = field(default_factory=list)
    publish_time: datetime | None = None
    publish_time_raw: str | None = None
    publish_time_source: str | None = None
    publish_display: str | None = None
    publish_location: str | None = None
    like_count: int = 0
    collect_count: int = 0
    comment_count: int = 0
    share_count: int = 0
    comments: list[NormalizedComment] = field(default_factory=list)
    detail_available: bool = False

    @property
    def interaction_values(self) -> tuple[int, int, int, int]:
        return self.like_count, self.collect_count, self.comment_count, self.share_count

    @property
    def interaction_count(self) -> int:
        return sum(self.interaction_values)

    @property
    def interaction_known_count(self) -> int:
        return self.interaction_count

    @property
    def data_completeness(self) -> float:
        return 1.0


@dataclass(slots=True)
class NormalizedProfile:
    user_id: str | None = None
    red_id: str | None = None
    nickname: str | None = None
    avatar_url: str | None = None
    description: str | None = None
    ip_location: str | None = None
    tags: list[str] = field(default_factory=list)
    following_count: int | None = None
    followers_count: int | None = None
    likes_collects_count: int | None = None


@dataclass(slots=True)
class NormalizedCollection:
    profile: NormalizedProfile
    notes: list[NormalizedNote]
    raw_meta: dict
