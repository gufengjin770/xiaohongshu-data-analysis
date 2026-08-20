#!/usr/bin/env python3
"""Collect one selected hot topic with the user's ordinary browser session."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from playwright.async_api import TimeoutError as PlaywrightTimeoutError, async_playwright

from collect_rednote import (
    ManualAccessTimeout,
    PassiveNetworkCapture,
    attr_of,
    close_note_detail,
    collect_note_detail,
    dismiss_cookie_banner,
    first_existing,
    open_browser,
    open_note_detail,
    reset_note_list_to_top,
    sanitize_html,
    save_debug_snapshot,
    text_of,
    wait_for_manual_access,
)
from models import Note
from selectors import DETAIL, LOGIN, NOTES, SEARCH
from utils import absolute_url, canonicalize_url, extract_note_id, parse_count, save_json


def log(message: str) -> None:
    print(message, flush=True)


def rednote_twin(url: str) -> str:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host == "xiaohongshu.com" or host.endswith(".xiaohongshu.com"):
        return urlunsplit(("https", "www.rednote.com", parts.path, parts.query, ""))
    return url


async def wait_for_cards(page, timeout: int = 15_000) -> None:
    union = ", ".join(SEARCH["ready"][:2])
    await page.locator(union).first.wait_for(state="visible", timeout=timeout)


async def wait_for_search_access(page) -> None:
    """Wait for late-hydrated cards or the ordinary login modal."""
    combined = ", ".join((*SEARCH["ready"][:2], *LOGIN["modal"]))
    try:
        await page.locator(combined).first.wait_for(state="visible", timeout=10_000)
    except PlaywrightTimeoutError:
        return
    await wait_for_manual_access(page)


async def open_search(page, source_url: str) -> str:
    log("[hotspot:opening] 正在打开 UApi 返回的热点搜索链接")
    try:
        await page.goto(source_url, wait_until="domcontentloaded", timeout=25_000)
        await dismiss_cookie_banner(page)
        await wait_for_search_access(page)
        await wait_for_cards(page)
        return page.url
    except ManualAccessTimeout:
        raise
    except Exception as original_error:
        fallback = rednote_twin(source_url)
        if fallback == source_url:
            raise RuntimeError(f"热点搜索页未出现作品卡片：{original_error}") from original_error
        log("[hotspot:opening] 小红书域名未显示作品，切换同路径 RedNote 页面")
    await page.goto(fallback, wait_until="domcontentloaded", timeout=60_000)
    await dismiss_cookie_banner(page)
    await wait_for_search_access(page)
    try:
        await wait_for_cards(page, 30_000)
    except PlaywrightTimeoutError:
        body = " ".join((await page.locator("body").inner_text()).split())[:350]
        log(f"[hotspot:diagnostic] url={page.url} title={await page.title()} body={body}")
        await save_debug_snapshot(page, Path(__file__).resolve().parent / "debug" / "hotspot", "search_failed")
        raise
    return page.url


async def parse_search_card(card, fallback_index: int) -> tuple[Note, dict]:
    href = absolute_url(await attr_of(card, NOTES["cover_link"], "href"))
    raw_index = await card.get_attribute("data-index")
    try:
        index = int(raw_index) if raw_index is not None else fallback_index
    except ValueError:
        index = fallback_index
    title = await text_of(card, NOTES["title"])
    like_raw = await text_of(card, NOTES["like_count"])
    has_play = await first_existing(card, NOTES["play_icon"]) is not None
    note_id = extract_note_id(href)
    author_url = absolute_url(await attr_of(card, SEARCH["author_link"], "href"))
    author_id = None
    if author_url and "/user/profile/" in author_url:
        author_id = urlsplit(author_url).path.split("/user/profile/", 1)[1].split("/", 1)[0]
    note = Note(
        index=index,
        note_id=note_id,
        canonical_url=f"https://www.rednote.com/explore/{note_id}" if note_id else None,
        title_home=title,
        title=title,
        cover_url=absolute_url(await attr_of(card, NOTES["cover_image"], "src")),
        type_hint="video" if has_play else "image",
        like_count_home=parse_count(like_raw),
        like_count_home_raw=like_raw if like_raw and parse_count(like_raw) is None else None,
    )
    author = {
        "author_name": await text_of(card, SEARCH["author"]),
        "author_user_id": author_id,
        "author_url": canonicalize_url(author_url) if author_url else None,
    }
    return note, author


async def collect_search_cards(page, maximum: int) -> tuple[list[Note], dict[str, dict]]:
    collected: dict[str, Note] = {}
    authors: dict[str, dict] = {}
    unchanged = 0
    previous = -1
    while len(collected) < maximum and unchanged < 4:
        locator = page.locator(SEARCH["ready"][0])
        if not await locator.count():
            locator = page.locator(SEARCH["ready"][1])
        count = await locator.count()
        for position in range(count):
            note, author = await parse_search_card(locator.nth(position), position)
            # Virtualized search feeds can expose temporary/skeleton sections.
            # They are not real notes and must not count toward the 20 results.
            if not note.note_id or not note.title:
                continue
            key = note.note_id or note.canonical_url or f"dom:{position}:{note.title}"
            if key not in collected:
                collected[key] = note
                authors[key] = author
        current = len(collected)
        log(f"[hotspot:search] {min(current, maximum)}/{maximum}")
        unchanged = unchanged + 1 if current <= previous else 0
        previous = current
        if current >= maximum:
            break
        if count:
            await locator.nth(count - 1).scroll_into_view_if_needed()
        else:
            await page.mouse.wheel(0, 900)
        await page.wait_for_timeout(random.randint(900, 1500))
    notes = list(collected.values())[:maximum]
    return notes, {key: authors[key] for key in list(collected)[:maximum]}


async def collect_selected_details(page, notes: list[Note], limit: int, capture: PassiveNetworkCapture) -> None:
    selected = notes[:min(limit, len(notes))]
    if selected:
        await reset_note_list_to_top(page)
    for position, note in enumerate(selected, start=1):
        log(f"[hotspot:details] {position}/{len(selected)}")
        capture.current_note_id = note.note_id
        try:
            await wait_for_manual_access(page)
            mask = await open_note_detail(page, note)
            await mask.locator("#detail-title").wait_for(state="visible", timeout=25_000)
            try:
                await mask.locator(".interact-container .buttons.engage-bar-style").wait_for(state="attached", timeout=15_000)
            except PlaywrightTimeoutError:
                pass
            try:
                await mask.locator(".comments-container .total").wait_for(state="visible", timeout=8_000)
            except PlaywrightTimeoutError:
                # Notes can have no loaded comments; the bounded wait also
                # gives the title/description/engagement DOM time to hydrate.
                await page.wait_for_timeout(700)
            if position == 1 and os.getenv("HOTSPOT_DEBUG") == "1":
                await save_debug_snapshot(page, Path(__file__).resolve().parent / "debug" / "hotspot", "detail_first")
            note.detail = await collect_note_detail(mask, note)
            await capture.drain()
            if note.note_id:
                capture.enrich(note.note_id, note.detail)
            note.detail_status = "success"
        except Exception as exc:
            note.detail_status = "failed"
            note.error = sanitize_html(str(exc))[:500]
            log(f"[hotspot:warning] {note.error}")
            if await first_existing(page, LOGIN["modal"]):
                break
        finally:
            try:
                await close_note_detail(page)
            except Exception:
                pass
            capture.current_note_id = None


def serialize_note(note: Note, author: dict) -> dict:
    detail = note.detail
    metrics = {
        "like_count": detail.like_count if detail and detail.like_count is not None else note.like_count_home,
        "collect_count": detail.collect_count if detail else None,
        "comment_count": detail.comment_count if detail else None,
        "share_count": detail.share_count if detail else None,
    }
    engagement_values = [metrics["like_count"], metrics["collect_count"], metrics["comment_count"]]
    interaction = sum(value for value in engagement_values if value is not None) if all(value is not None for value in engagement_values) else None
    return {
        "note_id": note.note_id, "title": note.title, "cover_url": note.cover_url,
        "type": note.type or note.type_hint or "unknown", "canonical_url": note.canonical_url,
        **author, **metrics, "interaction_count": interaction,
        "publish_display": detail.publish_display if detail else None,
        "publish_time": detail.publish_time if detail else None,
        "publish_location": detail.publish_location if detail else None,
        "description": detail.description if detail else None,
        "hashtags": detail.hashtags if detail else [],
        "comments": [asdict(comment) for comment in detail.comments] if detail else [],
        "detail_status": note.detail_status, "error": note.error,
    }


def aggregate_authors(notes: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for note in notes:
        key = note.get("author_user_id") or note.get("author_name")
        if key:
            groups[str(key)].append(note)
    result = []
    for key, rows in groups.items():
        interactions = [row["interaction_count"] for row in rows if row.get("interaction_count") is not None]
        likes = [row["like_count"] for row in rows if row.get("like_count") is not None]
        first = rows[0]
        result.append({
            "author_key": key, "author_user_id": first.get("author_user_id"), "author_name": first.get("author_name"),
            "author_url": first.get("author_url"), "note_count": len(rows),
            "known_interaction_notes": len(interactions),
            "total_interaction": sum(interactions) if interactions else None,
            "avg_interaction": sum(interactions) / len(interactions) if interactions else None,
            "avg_like": sum(likes) / len(likes) if likes else None,
        })
    return sorted(result, key=lambda row: (row["total_interaction"] is None, -(row["total_interaction"] or 0), -row["note_count"]))


async def run(args: argparse.Namespace) -> int:
    root = Path(__file__).resolve().parent
    capture = PassiveNetworkCapture(root / "debug" / "hotspot", False)
    opened_url = None
    notes: list[Note] = []
    author_by_key: dict[str, dict] = {}
    warnings: list[str] = []
    try:
        async with async_playwright() as playwright:
            context, page = await open_browser(playwright, root / "browser_profile")
            try:
                capture.attach(page)
                opened_url = await open_search(page, args.search_url)
                notes, author_by_key = await collect_search_cards(page, args.max_notes)
                await collect_selected_details(page, notes, args.detail_notes, capture)
            finally:
                await context.close()
    except Exception as exc:
        warnings.append(sanitize_html(str(exc))[:500])
        log(f"[hotspot:error] {warnings[-1]}")
    serialized = []
    keys = list(author_by_key)
    for index, note in enumerate(notes):
        key = keys[index] if index < len(keys) else ""
        serialized.append(serialize_note(note, author_by_key.get(key, {})))
    result = {
        "topic_id": args.topic_id, "title": args.title, "source_url": args.search_url,
        "opened_url": opened_url, "collected_at": datetime.now(timezone.utc).isoformat(),
        "requested_search_notes": args.max_notes, "requested_detail_notes": args.detail_notes,
        "actual_search_notes": len(serialized),
        "actual_detail_notes": sum(note["detail_status"] == "success" for note in serialized),
        "notes": serialized, "authors": aggregate_authors(serialized), "warnings": warnings,
    }
    save_json(Path(args.output), result)
    log(f"[hotspot:done] {len(serialized)} notes")
    return 0 if serialized else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="采集一个小红书热点的搜索结果")
    parser.add_argument("--topic-id", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--search-url", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-notes", type=int, default=20)
    parser.add_argument("--detail-notes", type=int, default=10)
    return parser.parse_args()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(asyncio.run(run(parse_args())))
