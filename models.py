"""Output schema represented as standard-library dataclasses."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Comment:
    comment_id: str | None = None
    author: str | None = None
    author_user_id: str | None = None
    content: str | None = None
    date_display: str | None = None
    location: str | None = None
    like_count: int | None = None
    like_count_display: str | None = None
    reply_count: int | None = None
    reply_count_display: str | None = None
    is_sub_comment: bool = False


@dataclass
class NoteDetail:
    description: str | None = None
    hashtags: list[str] = field(default_factory=list)
    publish_display: str | None = None
    publish_time: str | None = None
    publish_time_source: str = "dom_display"
    publish_location: str | None = None
    like_count: int | None = None
    collect_count: int | None = None
    comment_count: int | None = None
    share_count: int | None = None
    share_count_source: str = "not_available"
    share_button_present: bool = False
    comment_count_display: int | None = None
    comments: list[Comment] = field(default_factory=list)
    has_video_player: bool = False
    video_blob_present: bool = False


@dataclass
class Note:
    index: int | None = None
    note_id: str | None = None
    canonical_url: str | None = None
    title_home: str | None = None
    title: str | None = None
    cover_url: str | None = None
    type_hint: str | None = None
    type: str | None = None
    like_count_home: int | None = None
    like_count_home_raw: str | None = None
    detail_status: str = "not_requested"
    detail: NoteDetail | None = None
    error: str | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class Profile:
    user_id: str
    red_id: str | None = None
    nickname: str | None = None
    avatar_url: str | None = None
    description: str | None = None
    ip_location: str | None = None
    tags: list[str] = field(default_factory=list)
    following_count: int | None = None
    followers_count: int | None = None
    likes_collects_count: int | None = None
    interaction_raw_values: dict[str, str] = field(default_factory=dict)


@dataclass
class Meta:
    platform: str
    collected_at: str
    profile_url: str
    requested_max_notes: int
    requested_detail_notes: int
    actual_notes_collected: int = 0
    actual_details_collected: int = 0
    capture_json: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class CollectionResult:
    meta: Meta
    profile: Profile
    notes: list[Note] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
