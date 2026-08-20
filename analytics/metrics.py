"""Pure analytics functions using zero for unavailable interaction counts."""

from __future__ import annotations

import re
from collections import Counter
from statistics import mean, median
from typing import Any, Callable, Iterable

from .schemas import NormalizedNote

METRICS = ("like_count", "collect_count", "comment_count", "share_count")
TIME_BUCKETS = (
    (0, "00:00–02:59"), (3, "03:00–05:59"), (6, "06:00–08:59"), (9, "09:00–11:59"),
    (12, "12:00–14:59"), (15, "15:00–17:59"), (18, "18:00–20:59"), (21, "21:00–23:59"),
)
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAYS_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
EMOJI_RE = re.compile("[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF\u2600-\u27BF]")


def rounded(value: float | None) -> float | None:
    return round(value, 2) if value is not None else None


def average(values: Iterable[int | None]) -> tuple[float | None, int]:
    known = [value for value in values if value is not None]
    return (rounded(mean(known)) if known else None, len(known))


def total_summary(notes: list[NormalizedNote], field: str) -> dict[str, int | None]:
    values = [getattr(note, field) for note in notes]
    known = [value for value in values if value is not None]
    return {
        "total": sum(known) if known else None,
        "known_notes": len(known),
        "missing_notes": len(values) - len(known),
    }


def note_rank_payload(note: NormalizedNote) -> dict[str, Any]:
    return {
        "note_id": note.note_id,
        "title": note.title,
        "cover_url": note.cover_url,
        "type": note.type,
        "like_count": note.like_count,
        "collect_count": note.collect_count,
        "comment_count": note.comment_count,
        "share_count": note.share_count,
        "interaction_count": note.interaction_count,
        "interaction_known_count": note.interaction_known_count,
        "publish_time": note.publish_time.isoformat() if note.publish_time else None,
        "canonical_url": note.canonical_url,
    }


def rank_notes(notes: list[NormalizedNote], value: Callable[[NormalizedNote], int | None], limit: int = 10) -> list[dict[str, Any]]:
    eligible = [note for note in notes if value(note) is not None]
    eligible.sort(key=lambda note: (value(note) or 0, note.note_id or ""), reverse=True)
    result = []
    for rank, note in enumerate(eligible[:limit], 1):
        payload = note_rank_payload(note)
        payload["rank"] = rank
        result.append(payload)
    return result


def group_metrics(notes: list[NormalizedNote]) -> dict[str, Any]:
    result: dict[str, Any] = {"count": len(notes)}
    for field in METRICS:
        avg, known = average(getattr(note, field) for note in notes)
        short = field.removesuffix("_count")
        result[f"avg_{short}"] = avg
        result[f"{short}_known_count"] = known
    interactions = [note.interaction_count for note in notes if note.interaction_count is not None]
    result["avg_interaction"] = rounded(mean(interactions)) if interactions else None
    result["median_interaction"] = rounded(median(interactions)) if interactions else None
    result["interaction_known_count"] = len(interactions)
    return result


def content_type_metrics(notes: list[NormalizedNote]) -> dict[str, Any]:
    return {kind: group_metrics([note for note in notes if note.type == kind]) for kind in ("image", "video", "unknown")}


def publish_time_metrics(notes: list[NormalizedNote]) -> list[dict[str, Any]]:
    rows = []
    for start, label in TIME_BUCKETS:
        selected = [note for note in notes if note.publish_time and note.publish_time.hour // 3 * 3 == start]
        rows.append({"label": label, "start_hour": start, **group_metrics(selected)})
    return rows


def weekday_metrics(notes: list[NormalizedNote]) -> list[dict[str, Any]]:
    rows = []
    for index, (weekday, label_zh) in enumerate(zip(WEEKDAYS, WEEKDAYS_ZH)):
        selected = [note for note in notes if note.publish_time and note.publish_time.weekday() == index]
        rows.append({"weekday": weekday, "label": label_zh, **group_metrics(selected)})
    return rows


def title_metrics(notes: list[NormalizedNote]) -> dict[str, Any]:
    titles = [note.title for note in notes if note.title is not None]
    lengths = [len(title) for title in titles]
    total = len(titles)

    def feature(pattern: re.Pattern[str]) -> dict[str, int | float]:
        count = sum(bool(pattern.search(title)) for title in titles)
        return {"count": count, "ratio": round(count / total, 4) if total else 0.0}

    return {
        "sample_count": total,
        "avg_title_length": rounded(mean(lengths)) if lengths else None,
        "median_title_length": rounded(median(lengths)) if lengths else None,
        "min_title_length": min(lengths) if lengths else None,
        "max_title_length": max(lengths) if lengths else None,
        "contains_number": feature(re.compile(r"\d")),
        "contains_emoji": feature(EMOJI_RE),
        "contains_question": feature(re.compile(r"[?？]")),
        "contains_exclamation": feature(re.compile(r"[!！]")),
        "contains_pipe": feature(re.compile(r"[|｜]")),
        "contains_english": feature(re.compile(r"[A-Za-z]")),
    }


def hashtag_metrics(notes: list[NormalizedNote], limit: int = 20) -> list[dict[str, Any]]:
    counter: Counter[str] = Counter()
    for note in notes:
        counter.update({tag.strip().removeprefix("#") for tag in note.hashtags if tag.strip()})
    denominator = len(notes)
    return [
        {"tag": tag, "count": count, "ratio": round(count / denominator, 4) if denominator else 0.0}
        for tag, count in sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:limit]
    ]
