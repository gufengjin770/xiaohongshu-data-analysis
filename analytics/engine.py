"""CLI and orchestration for deterministic dashboard JSON generation."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .metrics import (
    METRICS,
    content_type_metrics,
    hashtag_metrics,
    publish_time_metrics,
    rank_notes,
    title_metrics,
    total_summary,
    weekday_metrics,
)
from .normalize import normalize_collection
from .schemas import NormalizedNote

DEFAULT_TIMEZONE = "Europe/London"


def note_payload(note: NormalizedNote) -> dict[str, Any]:
    return {
        "note_id": note.note_id,
        "cover_url": note.cover_url,
        "type": note.type,
        "title": note.title,
        "description": note.description,
        "description_preview": (note.description[:120] + "…") if note.description and len(note.description) > 120 else note.description,
        "publish_time": note.publish_time.isoformat() if note.publish_time else None,
        "publish_time_raw": note.publish_time_raw,
        "publish_time_source": note.publish_time_source,
        "publish_display": note.publish_display,
        "publish_location": note.publish_location,
        "like_count": note.like_count,
        "collect_count": note.collect_count,
        "comment_count": note.comment_count,
        "share_count": note.share_count,
        "interaction_count": note.interaction_count,
        "interaction_known_count": note.interaction_known_count,
        "data_completeness": note.data_completeness,
        "hashtags": note.hashtags,
        "canonical_url": note.canonical_url,
        "detail_available": note.detail_available,
        "loaded_comments_count": len(note.comments),
        "comments": [asdict(comment) for comment in note.comments],
    }


def build_dashboard(raw: dict[str, Any], raw_file: str | None = None, timezone_name: str | None = None) -> dict[str, Any]:
    timezone_name = timezone_name or os.getenv("ANALYSIS_TIMEZONE", DEFAULT_TIMEZONE)
    collection = normalize_collection(raw, timezone_name)
    notes = collection.notes
    generated_at = datetime.now(timezone.utc)
    user_id = collection.profile.user_id or "unknown"
    analysis_id = f"{user_id}_{generated_at.strftime('%Y%m%d_%H%M%S')}"

    totals = {field: total_summary(notes, field) for field in METRICS}
    complete = [note for note in notes if note.interaction_count is not None]
    interaction_total = sum(note.interaction_count for note in complete) if len(complete) == len(notes) and notes else None
    interaction_known_total = sum(note.interaction_known_count for note in notes)
    overview: dict[str, Any] = {"sample_note_count": len(notes)}
    for field, summary in totals.items():
        key = field.removesuffix("_count")
        overview[f"{key}_total"] = summary["total"]
        overview[f"{key}_known_notes"] = summary["known_notes"]
        overview[f"{key}_missing_notes"] = summary["missing_notes"]
    overview.update({
        "interaction_total": interaction_total,
        "interaction_known_total": interaction_known_total,
        "interaction_complete_notes": len(complete),
        "interaction_incomplete_notes": len(notes) - len(complete),
    })

    top_notes = rank_notes(notes, lambda note: note.interaction_count)
    content_types = content_type_metrics(notes)
    sorted_notes = sorted(
        notes,
        key=lambda note: (
            note.interaction_count is not None,
            note.interaction_count if note.interaction_count is not None else note.interaction_known_count,
        ),
        reverse=True,
    )
    note_rows = []
    for rank, note in enumerate(sorted_notes, 1):
        row = note_payload(note)
        row["rank"] = rank
        note_rows.append(row)

    scatter = [
        {
            "note_id": note.note_id,
            "title": note.title,
            "x": note.like_count,
            "y": note.collect_count,
            "interaction_count": note.interaction_count,
            "type": note.type,
            "cover_url": note.cover_url,
        }
        for note in notes
        if note.like_count is not None and note.collect_count is not None
    ]
    return {
        "meta": {
            "analysis_id": analysis_id,
            "generated_at": generated_at.isoformat(),
            "analysis_timezone": timezone_name,
            "raw_file": raw_file,
            "platform": collection.raw_meta.get("platform", "rednote"),
            "source_collected_at": collection.raw_meta.get("collected_at"),
            "sample_note_count": len(notes),
            "interaction_missing_policy": "zero",
        },
        "profile": asdict(collection.profile),
        "overview": overview,
        "top_notes": top_notes,
        "metric_rankings": {
            "top_by_like": rank_notes(notes, lambda note: note.like_count),
            "top_by_collect": rank_notes(notes, lambda note: note.collect_count),
            "top_by_comment": rank_notes(notes, lambda note: note.comment_count),
            "top_by_share": rank_notes(notes, lambda note: note.share_count),
        },
        "content_types": content_types,
        "publish_time_analysis": publish_time_metrics(notes),
        "weekday_analysis": weekday_metrics(notes),
        "title_analysis": title_metrics(notes),
        "hashtag_analysis": hashtag_metrics(notes),
        "scatter": scatter,
        "notes": note_rows,
    }


def run_analytics(raw_path: Path | str, output_dir: Path | str | None = None, timezone_name: str | None = None) -> tuple[dict[str, Any], Path]:
    raw_path = Path(raw_path).resolve()
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    dashboard = build_dashboard(raw, str(raw_path), timezone_name)
    destination_dir = Path(output_dir).resolve() if output_dir else raw_path.parent
    destination_dir.mkdir(parents=True, exist_ok=True)
    output_path = destination_dir / f"dashboard_{dashboard['meta']['analysis_id']}.json"
    output_path.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2), encoding="utf-8")
    return dashboard, output_path


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="从 RedNote raw profile JSON 生成 dashboard JSON")
    parser.add_argument("raw_json", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--timezone", default=os.getenv("ANALYSIS_TIMEZONE", DEFAULT_TIMEZONE))
    args = parser.parse_args()
    _, output_path = run_analytics(args.raw_json, args.output_dir, args.timezone)
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
