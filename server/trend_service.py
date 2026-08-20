from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable


FAST_RISING = "fast_rising"
RISING = "rising"
STABLE = "stable"
FALLING = "falling"
NEW = "new"


def _datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _percent(current: float | None, previous: float | None) -> float | None:
    if current is None or previous in (None, 0):
        return None
    return round((current - previous) / previous * 100, 2)


def trend_status(rank_change: int | None, hot_change_percent: float | None, snapshot_count: int) -> str:
    if snapshot_count <= 1 or (rank_change is None and hot_change_percent is None):
        return NEW
    if (rank_change is not None and rank_change >= 5) or (hot_change_percent is not None and hot_change_percent >= 15):
        return FAST_RISING
    if (rank_change is not None and rank_change >= 2) or (hot_change_percent is not None and hot_change_percent >= 5):
        return RISING
    rank_stable = rank_change is None or -1 <= rank_change <= 1
    hot_stable = hot_change_percent is None or -5 < hot_change_percent < 5
    if rank_stable and hot_stable:
        return STABLE
    return FALLING


def calculate_trend(history: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Calculate a topic trend from real snapshots ordered newest first."""
    snapshots = sorted(
        (dict(item) for item in history),
        key=lambda item: (_datetime(item.get("fetched_at")) or datetime.min.replace(tzinfo=timezone.utc)),
        reverse=True,
    )
    current = snapshots[0] if snapshots else {}
    previous = snapshots[1] if len(snapshots) > 1 else None
    current_rank = current.get("rank")
    previous_rank = previous.get("rank") if previous else None
    rank_change = previous_rank - current_rank if isinstance(current_rank, int) and isinstance(previous_rank, int) else None
    current_hot = current.get("hot_value_numeric")
    previous_hot = previous.get("hot_value_numeric") if previous else None
    hot_change = _percent(current_hot, previous_hot)

    current_time = _datetime(current.get("fetched_at"))
    one_hour_snapshot: dict[str, Any] | None = None
    if current_time:
        candidates = []
        for item in snapshots[1:]:
            item_time = _datetime(item.get("fetched_at"))
            if item_time:
                minutes = (current_time - item_time).total_seconds() / 60
                if 45 <= minutes <= 75:
                    candidates.append((abs(minutes - 60), item))
        if candidates:
            one_hour_snapshot = min(candidates, key=lambda pair: pair[0])[1]

    one_hour_change = _percent(current_hot, one_hour_snapshot.get("hot_value_numeric") if one_hour_snapshot else None)
    first_time = _datetime(snapshots[-1].get("fetched_at")) if snapshots else None
    last_time = current_time
    duration_hours = round((last_time - first_time).total_seconds() / 3600, 2) if first_time and last_time else None
    status = trend_status(rank_change, hot_change, len(snapshots))
    return {
        "current_rank": current_rank,
        "previous_rank": previous_rank,
        "rank_change": rank_change,
        "current_hot_value": current_hot,
        "current_hot_value_raw": current.get("hot_value"),
        "previous_hot_value": previous_hot,
        "previous_hot_value_raw": previous.get("hot_value") if previous else None,
        "hot_change_percent": hot_change,
        "one_hour_change_percent": one_hour_change,
        "one_hour_snapshot_at": one_hour_snapshot.get("fetched_at") if one_hour_snapshot else None,
        "first_seen_at": snapshots[-1].get("fetched_at") if snapshots else None,
        "last_seen_at": current.get("fetched_at"),
        "snapshot_count": len(snapshots),
        "duration_hours": duration_hours,
        "status": status,
    }


def build_trend_focus(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    rising = [item for item in items if item["trend"]["status"] in {FAST_RISING, RISING}]
    rising.sort(key=lambda item: (item["trend"]["rank_change"] or 0, item["trend"]["hot_change_percent"] or 0), reverse=True)
    new_items = [item for item in items if item["trend"]["status"] == NEW]
    persistent = [item for item in items if (item["trend"].get("duration_hours") or 0) >= 1 and item["trend"]["snapshot_count"] >= 3]
    persistent.sort(key=lambda item: item["trend"]["duration_hours"], reverse=True)
    return {"fastest_rising": rising[:3], "new_on_board": new_items[:3], "persistent": persistent[:3]}
