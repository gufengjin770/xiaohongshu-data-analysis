"""Pure parsing, URL-safety and output helpers."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

SENSITIVE_QUERY_PARTS = (
    "xsec_token",
    "xsec_source",
    "token",
    "authorization",
    "session",
    "cookie",
    "signature",
    "sign",
)
PROFILE_PATH_RE = re.compile(r"/user/profile/([^/?#]+)")
NOTE_ID_RE = re.compile(r"(?:/user/profile/[^/?#]+/|/explore/|/search_result/)([^/?#]+)")
NUMBER_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


def parse_count(value: str | None) -> int | None:
    """Parse RedNote counts such as 123, 1.2万, 3万 and 1.5w.

    Returns ``None`` rather than inventing a value when text is ambiguous.
    """
    if value is None:
        return None
    text = value.strip().replace(",", "").replace("，", "")
    # Values such as "10+" are lower bounds, not exact counts.  Returning 10
    # would silently change their meaning, so callers preserve the raw text.
    if "+" in text:
        return None
    match = NUMBER_RE.search(text)
    if not match:
        return None
    try:
        number = float(match.group())
    except ValueError:
        return None
    suffix = text[match.end() :].strip().lower()
    if suffix.startswith(("万", "w")):
        number *= 10_000
    elif suffix.startswith(("亿",)):
        number *= 100_000_000
    elif suffix.startswith(("k",)):
        number *= 1_000
    return int(number)


def extract_user_id(url: str) -> str:
    match = PROFILE_PATH_RE.search(urlsplit(url).path)
    if not match:
        raise ValueError("URL 中未找到 /user/profile/<user_id>")
    return match.group(1)


def normalize_profile_url(url: str) -> str:
    """Map the Chinese Xiaohongshu profile host to its working RedNote twin."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host == "xiaohongshu.com" or host.endswith(".xiaohongshu.com"):
        return urlunsplit(("https", "www.rednote.com", parts.path, parts.query, ""))
    return url


def extract_note_id(url: str | None) -> str | None:
    if not url:
        return None
    match = NOTE_ID_RE.search(urlsplit(url).path)
    return match.group(1) if match else None


def absolute_url(url: str | None, base: str = "https://www.rednote.com") -> str | None:
    return urljoin(base, url) if url else None


def _is_sensitive_query_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(part in normalized for part in SENSITIVE_QUERY_PARTS)


def canonicalize_url(url: str) -> str:
    """Remove every query/fragment from output-facing profile/note URLs."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme or "https", parts.netloc, parts.path.rstrip("/"), "", ""))


def redact_url(url: str) -> str:
    """Keep useful query parameters while replacing credential-like values."""
    parts = urlsplit(url)
    query = [
        (key, "[REDACTED]" if _is_sensitive_query_key(key) else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    encoded_query = urlencode(query).replace("%5BREDACTED%5D", "[REDACTED]")
    return urlunsplit((parts.scheme, parts.netloc, parts.path, encoded_query, ""))


def strip_prefix(text: str | None, prefixes: Iterable[str]) -> str | None:
    if text is None:
        return None
    result = text.strip()
    for prefix in prefixes:
        if result.lower().startswith(prefix.lower()):
            return result[len(prefix) :].lstrip("：: ")
    return result or None


def unique_nonempty(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        cleaned = value.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def split_publish_display(value: str | None) -> tuple[str | None, str | None]:
    """Return raw display and only an explicitly displayed location.

    No date/time inference is performed.
    """
    if not value:
        return None, None
    display = " ".join(value.split())
    parts = display.rsplit(maxsplit=1)
    candidate = parts[1] if len(parts) == 2 else None
    # English dates such as "Feb 9" are dates, not a location named "9".
    location = candidate if candidate and not re.fullmatch(r"\d{1,4}(?:[-/:.]\d{1,2})*(?:\s*[AP]M)?", candidate, re.I) else None
    return display, location


def iter_json_nodes(value: Any) -> Iterable[tuple[str | None, Any]]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            yield str(key), child
            yield from iter_json_nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield None, child
            yield from iter_json_nodes(child)


def json_matched_keys(value: Any, note_id: str | None = None) -> list[str]:
    keywords = ("note", "note_id", "title", "desc", "time", "timestamp", "publish", "interact", "like", "liked", "collect", "comment", "share", "type", "image", "video")
    matched: set[str] = set()
    serialized_has_id = False
    for key, child in iter_json_nodes(value):
        if key and any(word in key.lower() for word in keywords):
            matched.add(key)
        if note_id and isinstance(child, str) and note_id in child:
            serialized_has_id = True
    if serialized_has_id:
        matched.add("note_id_value")
    return sorted(matched)


def json_contains_note_id(value: Any, note_id: str) -> bool:
    return any(isinstance(child, str) and note_id in child for _, child in iter_json_nodes(value))


def find_network_value(value: Any, note_id: str, candidate_keys: tuple[str, ...]) -> Any:
    """Find a field only inside an object that explicitly contains note_id."""
    def find_key_in_subtree(node: Any, wanted_key: str) -> Any:
        if isinstance(node, Mapping):
            for key, child in node.items():
                if str(key).lower() == wanted_key.lower():
                    return child
            for child in node.values():
                found = find_key_in_subtree(child, wanted_key)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for child in node:
                found = find_key_in_subtree(child, wanted_key)
                if found is not None:
                    return found
        return None

    if isinstance(value, Mapping):
        direct_values = [str(v) for v in value.values() if isinstance(v, (str, int))]
        if note_id in direct_values or value.get("note_id") == note_id or value.get("noteId") == note_id:
            for key in candidate_keys:
                found = find_key_in_subtree(value, key)
                if found is not None:
                    return found
        for child in value.values():
            result = find_network_value(child, note_id, candidate_keys)
            if result is not None:
                return result
    elif isinstance(value, list):
        for child in value:
            result = find_network_value(child, note_id, candidate_keys)
            if result is not None:
                return result
    return None


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def save_csv(path: Path, notes: list[dict[str, Any]]) -> None:
    fields = ["index", "note_id", "title", "type", "publish_display", "like_count", "collect_count", "comment_count", "share_count", "hashtags", "canonical_url", "detail_status"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for note in notes:
            detail = note.get("detail") or {}
            writer.writerow({
                "index": note.get("index"),
                "note_id": note.get("note_id"),
                "title": note.get("title"),
                "type": note.get("type") or note.get("type_hint"),
                "publish_display": detail.get("publish_display"),
                "like_count": detail.get("like_count"),
                "collect_count": detail.get("collect_count"),
                "comment_count": detail.get("comment_count"),
                "share_count": detail.get("share_count"),
                "hashtags": "|".join(detail.get("hashtags") or []),
                "canonical_url": note.get("canonical_url"),
                "detail_status": note.get("detail_status"),
            })


def timestamp_slug(now: datetime | None = None) -> str:
    return (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
