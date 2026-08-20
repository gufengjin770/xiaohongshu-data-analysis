"""Adapt real collector JSON into a stable analytics schema."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .schemas import NormalizedCollection, NormalizedComment, NormalizedNote, NormalizedProfile


def safe_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped and stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def interaction_int(value: Any) -> int:
    """Apply the product rule that an unavailable interaction count is zero."""
    parsed = safe_int(value)
    return parsed if parsed is not None else 0


def analysis_zone(timezone_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"未知 ANALYSIS_TIMEZONE：{timezone_name}") from exc


def parse_publish_time(value: Any, timezone_name: str) -> datetime | None:
    if value in (None, ""):
        return None
    zone = analysis_zone(timezone_name)
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
            timestamp = float(value)
            if timestamp >= 100_000_000_000:
                timestamp /= 1000
            return datetime.fromtimestamp(timestamp, tz=timezone.utc).astimezone(zone)
        text = str(value).strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(zone)
    except (ValueError, OSError, OverflowError):
        return None


def normalize_type(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text == "video":
        return "video"
    if text in {"normal", "image", "images", "photo", "graphic"}:
        return "image"
    return "unknown"


def normalize_comment(raw: dict[str, Any]) -> NormalizedComment:
    return NormalizedComment(
        comment_id=raw.get("comment_id"),
        author=raw.get("author"),
        content=raw.get("content"),
        date_display=raw.get("date_display"),
        location=raw.get("location"),
        like_count=safe_int(raw.get("like_count")),
        reply_count=safe_int(raw.get("reply_count")),
    )


def normalize_note(raw: dict[str, Any], timezone_name: str) -> NormalizedNote:
    detail = raw.get("detail") if isinstance(raw.get("detail"), dict) else {}
    raw_comments = detail.get("comments") if isinstance(detail.get("comments"), list) else []
    hashtags = detail.get("hashtags") if isinstance(detail.get("hashtags"), list) else []
    publish_raw = detail.get("publish_time")
    raw_like = detail.get("like_count") if detail.get("like_count") is not None else raw.get("like_count_home")
    return NormalizedNote(
        note_id=raw.get("note_id"),
        canonical_url=raw.get("canonical_url"),
        cover_url=raw.get("cover_url"),
        type=normalize_type(raw.get("type") or raw.get("type_hint")),
        title=raw.get("title") or raw.get("title_home"),
        description=detail.get("description") or raw.get("description"),
        hashtags=[str(tag).removeprefix("#").strip() for tag in hashtags if str(tag).strip()],
        publish_time=parse_publish_time(publish_raw, timezone_name),
        publish_time_raw=str(publish_raw) if publish_raw not in (None, "") else None,
        publish_time_source=detail.get("publish_time_source"),
        publish_display=detail.get("publish_display") or raw.get("publish_display"),
        publish_location=detail.get("publish_location") or raw.get("publish_location"),
        like_count=interaction_int(raw_like),
        collect_count=interaction_int(detail.get("collect_count")),
        comment_count=interaction_int(detail.get("comment_count")),
        share_count=interaction_int(detail.get("share_count")),
        comments=[normalize_comment(item) for item in raw_comments if isinstance(item, dict)],
        detail_available=raw.get("detail_status") == "success" and bool(detail),
    )


def normalize_collection(raw: dict[str, Any], timezone_name: str) -> NormalizedCollection:
    profile_raw = raw.get("profile") if isinstance(raw.get("profile"), dict) else {}
    notes_raw = raw.get("notes") if isinstance(raw.get("notes"), list) else []
    profile = NormalizedProfile(
        user_id=profile_raw.get("user_id"),
        red_id=profile_raw.get("red_id"),
        nickname=profile_raw.get("nickname"),
        avatar_url=profile_raw.get("avatar_url"),
        description=profile_raw.get("description"),
        ip_location=profile_raw.get("ip_location"),
        tags=[str(tag) for tag in profile_raw.get("tags", []) if str(tag).strip()],
        following_count=safe_int(profile_raw.get("following_count")),
        followers_count=safe_int(profile_raw.get("followers_count")),
        likes_collects_count=safe_int(profile_raw.get("likes_collects_count")),
    )
    return NormalizedCollection(
        profile=profile,
        notes=[normalize_note(item, timezone_name) for item in notes_raw if isinstance(item, dict)],
        raw_meta=raw.get("meta") if isinstance(raw.get("meta"), dict) else {},
    )
