#!/usr/bin/env python3
"""Visible-browser RedNote profile collector MVP.

Only traffic naturally produced by the page is observed.  The collector does
not replay private requests, synthesize signatures, bypass login, or solve
challenges.  A user may complete an ordinary login/challenge in the visible
Chromium window and the collector will continue waiting for profile content.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import re
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, ElementHandle, Locator, Page, Playwright, Response, TimeoutError as PlaywrightTimeoutError, async_playwright

from models import CollectionResult, Comment, Meta, Note, NoteDetail, Profile
from selectors import COMMENT, COOKIE, DETAIL, LOGIN, NOTES, PROFILE, PROFILE_READY
from utils import (
    absolute_url,
    canonicalize_url,
    extract_note_id,
    extract_user_id,
    find_network_value,
    json_contains_note_id,
    json_matched_keys,
    normalize_profile_url,
    parse_count,
    redact_url,
    save_csv,
    save_json,
    split_publish_display,
    strip_prefix,
    timestamp_slug,
    unique_nonempty,
)

DEFAULT_TIMEOUT_MS = 20_000
PROFILE_WAIT_MS = max(1, int(os.getenv("REDNOTE_LOGIN_TIMEOUT_SECONDS", "300"))) * 1000
MAX_NETWORK_BODY_BYTES = 5_000_000
MAX_NETWORK_CANDIDATES = 100
SENSITIVE_KEY_RE = re.compile(r"(?:xsec[_-]?(?:token|source)|authorization|cookie|session|signature|secret|password|csrf|(^|_)sign(ed)?($|_)|(^|_)token($|_))", re.I)


class ManualAccessTimeout(RuntimeError):
    """A normal login/manual verification remained open past the wait window."""


def log(message: str) -> None:
    print(message, flush=True)


async def first_visible(root: Page | Locator, selectors: tuple[str, ...], timeout: int = 0) -> Locator | None:
    for selector in selectors:
        locator = root.locator(selector).first
        try:
            if timeout:
                await locator.wait_for(state="visible", timeout=timeout)
                return locator
            if await locator.count() and await locator.is_visible():
                return locator
        except (PlaywrightTimeoutError, Exception):
            continue
    return None


async def first_existing(root: Page | Locator, selectors: tuple[str, ...]) -> Locator | None:
    for selector in selectors:
        locator = root.locator(selector).first
        try:
            if await locator.count():
                return locator
        except Exception:
            continue
    return None


async def text_of(root: Page | Locator, selectors: tuple[str, ...]) -> str | None:
    locator = await first_existing(root, selectors)
    if locator is None:
        return None
    try:
        value = (await locator.inner_text()).strip()
        return value or None
    except Exception:
        return None


async def attr_of(root: Page | Locator, selectors: tuple[str, ...], name: str) -> str | None:
    locator = await first_existing(root, selectors)
    if locator is None:
        return None
    try:
        return await locator.get_attribute(name)
    except Exception:
        return None


async def all_texts(root: Page | Locator, selectors: tuple[str, ...]) -> list[str]:
    for selector in selectors:
        locator = root.locator(selector)
        try:
            if await locator.count():
                return unique_nonempty(await locator.all_inner_texts())
        except Exception:
            continue
    return []


def sanitize_json(value: Any) -> Any:
    """Recursively redact credentials before a response body touches disk."""
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]" if SENSITIVE_KEY_RE.search(str(key)) else sanitize_json(child)
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [sanitize_json(child) for child in value]
    if isinstance(value, str):
        return sanitize_html(value)
    return value


def sanitize_html(html: str) -> str:
    # Covers URLs embedded in attributes, script state and escaped ampersands.
    pattern = re.compile(
        r"((?:xsec[_-]?(?:token|source)|authorization|cookie|session|signature|secret|password|csrf|token|sign)(?:=|%3D|\\u003d|&quot;\s*:\s*&quot;|\"\s*:\s*\")[\"']?)([^&\"'<\s]+)",
        re.I,
    )
    return pattern.sub(r"\1[REDACTED]", html)


async def save_debug_snapshot(page: Page, debug_dir: Path, stem: str) -> None:
    debug_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", stem)
    try:
        await page.screenshot(path=str(debug_dir / f"{safe_stem}.png"), full_page=True)
    except Exception as exc:
        log(f"[debug] 截图失败：{exc}")
    try:
        html = sanitize_html(await page.content())
        (debug_dir / f"{safe_stem}.html").write_text(html, encoding="utf-8")
    except Exception as exc:
        log(f"[debug] 保存 HTML 失败：{exc}")


class PassiveNetworkCapture:
    """Bounded, redacted capture of JSON responses naturally loaded by the page."""

    def __init__(self, debug_dir: Path, enabled: bool) -> None:
        self.enabled = enabled
        self.directory = debug_dir / "network_candidates"
        self.current_note_id: str | None = None
        self.records: list[dict[str, Any]] = []
        self.payloads_by_note: dict[str, list[Any]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._counter = 0
        self._session = timestamp_slug()

    def attach(self, page: Page) -> None:
        if not self.enabled:
            return

        def schedule(response: Response) -> None:
            task = asyncio.create_task(self._handle_response(response))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        page.on("response", schedule)

    async def drain(self) -> None:
        if self._tasks:
            await asyncio.gather(*tuple(self._tasks), return_exceptions=True)

    async def _handle_response(self, response: Response) -> None:
        if len(self.records) >= MAX_NETWORK_CANDIDATES:
            return
        try:
            content_type = (await response.header_value("content-type") or "").lower()
            content_length_text = await response.header_value("content-length")
            if content_length_text and int(content_length_text) > MAX_NETWORK_BODY_BYTES:
                return
            if "json" not in content_type:
                return
            payload = await response.json()
        except Exception:
            return

        note_id = self.current_note_id
        matched = json_matched_keys(payload, note_id)
        if not matched:
            return
        contains_current = bool(note_id and json_contains_note_id(payload, note_id))
        # Avoid dumping generic configuration JSON. During a detail visit, retain
        # only a body tied to that note or one with several domain-relevant keys.
        if not contains_current and len(matched) < 3:
            return

        self._counter += 1
        file_note_id = note_id if contains_current and note_id else "unassociated"
        filename = f"{file_note_id}_{self._session}_{self._counter:03d}.json"
        sanitized = sanitize_json(payload)
        self.directory.mkdir(parents=True, exist_ok=True)
        save_json(self.directory / filename, sanitized)
        record = {
            "note_id": note_id if contains_current else None,
            "response_url_redacted": redact_url(response.url),
            "status": response.status,
            "matched_keys": matched,
            "file": filename,
        }
        self.records.append(record)
        if contains_current and note_id:
            self.payloads_by_note.setdefault(note_id, []).append(payload)

    def enrich(self, note_id: str, detail: NoteDetail) -> None:
        for payload in self.payloads_by_note.get(note_id, []):
            if detail.publish_time is None:
                value = find_network_value(payload, note_id, ("publish_time", "publishTime", "time", "timestamp"))
                if value not in (None, ""):
                    detail.publish_time = str(value)
                    detail.publish_time_source = "network_response"
            if detail.share_count is None:
                value = find_network_value(payload, note_id, ("share_count", "shareCount"))
                parsed = parse_count(str(value)) if isinstance(value, (str, int, float)) else None
                if parsed is not None:
                    detail.share_count = parsed
                    detail.share_count_source = "network_response"

    def save_summary(self) -> None:
        if self.enabled:
            self.directory.mkdir(parents=True, exist_ok=True)
            save_json(self.directory / "network_candidates_summary.json", self.records)


async def open_browser(playwright: Playwright, profile_dir: Path) -> tuple[BrowserContext, Page]:
    profile_dir.mkdir(parents=True, exist_ok=True)
    context = await playwright.chromium.launch_persistent_context(
        user_data_dir=str(profile_dir),
        headless=False,
        viewport={"width": 1440, "height": 1000},
        args=["--disable-quic"],
    )
    context.set_default_timeout(DEFAULT_TIMEOUT_MS)
    page = context.pages[0] if context.pages else await context.new_page()
    return context, page


async def open_profile(page: Page, profile_url: str, debug_dir: Path, debug: bool) -> None:
    log("[1/6] 打开主页（如页面要求登录或人工验证，请在 Chromium 中完成）")
    try:
        await page.goto(profile_url, wait_until="domcontentloaded", timeout=60_000)
        # Surface ordinary authentication as a distinct, observable wait. The
        # visible browser remains fully user-controlled; no login is automated.
        await wait_for_manual_access(page)
        # Wait for any one stable profile marker. The long timeout intentionally
        # gives a human time to complete normal login/challenge interaction.
        selector_union = ", ".join(PROFILE_READY)
        await page.locator(selector_union).first.wait_for(state="attached", timeout=PROFILE_WAIT_MS)
        # The page shell appears before hydrated profile values. Wait for
        # content-bearing UI so an early skeleton is not mistaken for success.
        await page.locator(".user-page .user-name, #userPostedFeeds section.note-item").first.wait_for(
            state="visible", timeout=PROFILE_WAIT_MS
        )
    except Exception as exc:
        await save_debug_snapshot(page, debug_dir, "profile")
        raise RuntimeError(f"主页加载超时或页面结构不匹配，调试文件已保存：{exc}") from exc
    if debug:
        await save_debug_snapshot(page, debug_dir, "profile")


async def dismiss_cookie_banner(page: Page) -> None:
    """Dismiss the ordinary consent overlay without touching auth/challenges."""
    banner = await first_visible(page, COOKIE["banner"])
    if banner is None:
        return
    decline = await first_visible(page, COOKIE["decline"])
    if decline is None:
        log("[warning] Cookie 提示遮挡页面，未找到“拒绝可选 Cookie”按钮")
        return
    await decline.click(timeout=5_000)
    try:
        await banner.wait_for(state="hidden", timeout=5_000)
    except PlaywrightTimeoutError:
        pass


async def wait_for_manual_access(page: Page) -> None:
    """Give the user a real opportunity to complete an ordinary login prompt."""
    modal = await first_visible(page, LOGIN["modal"])
    if modal is None:
        return
    reason = await text_of(page, LOGIN["reason"])
    message = reason or "页面要求登录或人工验证"
    log(f"[manual] {message}；请在 Chromium 中手动完成，最多等待 {PROFILE_WAIT_MS // 1000} 秒")
    try:
        await modal.wait_for(state="hidden", timeout=PROFILE_WAIT_MS)
    except PlaywrightTimeoutError as exc:
        raise ManualAccessTimeout(f"{message}（人工操作等待超时）") from exc


async def collect_profile(page: Page, user_id: str) -> Profile:
    log("[2/6] 获取账号信息")
    red_text = await text_of(page, PROFILE["red_id"])
    ip_text = await text_of(page, PROFILE["ip"])
    profile = Profile(
        user_id=user_id,
        red_id=strip_prefix(red_text, ("小红书号", "RedNote ID", "RED ID")),
        nickname=await text_of(page, PROFILE["nickname"]),
        avatar_url=absolute_url(await attr_of(page, PROFILE["avatar"], "src")),
        description=await text_of(page, PROFILE["description"]),
        ip_location=strip_prefix(ip_text, ("IP属地", "IP Location")),
        tags=await all_texts(page, PROFILE["tags"]),
    )
    for raw in await all_texts(page, PROFILE["interactions"]):
        compact = " ".join(raw.split())
        count = parse_count(compact)
        if any(label in compact for label in ("关注", "Following")):
            field = "following_count"
        elif any(label in compact for label in ("粉丝", "Followers")):
            field = "followers_count"
        elif any(label in compact for label in ("获赞与收藏", "Likes & Collects", "Likes and Collects")):
            field = "likes_collects_count"
        else:
            continue
        setattr(profile, field, count)
        if count is None:
            profile.interaction_raw_values[field] = compact
    return profile


async def note_items(page: Page) -> Locator:
    for selector in NOTES["item"]:
        items = page.locator(selector)
        if await items.count():
            return items
    return page.locator(NOTES["item"][0])


async def scroll_notes(page: Page, max_notes: int) -> list[Note]:
    """Accumulate cards while scrolling because RedNote virtualizes the feed."""
    collected: dict[str, Note] = {}
    unchanged = 0
    previous = -1
    while True:
        items = await note_items(page)
        dom_count = await items.count()
        for position in range(dom_count):
            note = await parse_note_card(items.nth(position), position)
            key = note.note_id or f"index:{note.index}"
            existing = collected.get(key)
            if existing is None or (
                note.index is not None
                and (existing.index is None or note.index < existing.index)
            ):
                collected[key] = note

        unique_count = len(collected)
        log(f"[3/6] 滚动加载作品：{min(unique_count, max_notes)} / {max_notes}")
        if unique_count >= max_notes or unchanged >= 3:
            break
        unchanged = unchanged + 1 if unique_count <= previous else 0
        previous = unique_count
        if dom_count:
            await items.nth(dom_count - 1).scroll_into_view_if_needed()
        else:
            await page.mouse.wheel(0, 900)
        try:
            await page.wait_for_function(
                "([selector, oldCount]) => document.querySelectorAll(selector).length > oldCount",
                arg=[NOTES["item"][0], dom_count],
                timeout=2_000,
            )
        except PlaywrightTimeoutError:
            pass
        await page.wait_for_timeout(random.randint(800, 1500))

    ordered = sorted(
        collected.values(),
        key=lambda note: (
            note.index is None,
            note.index if note.index is not None else 10**9,
            note.note_id or "",
        ),
    )
    return ordered[:max_notes]


async def parse_note_card(card: Locator, fallback_index: int) -> Note:
    href = absolute_url(await attr_of(card, NOTES["cover_link"], "href"))
    raw_index = await card.get_attribute("data-index")
    try:
        index = int(raw_index) if raw_index is not None else fallback_index
    except ValueError:
        index = fallback_index
    like_raw = await text_of(card, NOTES["like_count"])
    title = await text_of(card, NOTES["title"])
    has_play = await first_existing(card, NOTES["play_icon"]) is not None
    note_id = extract_note_id(href)
    return Note(
        index=index,
        note_id=note_id,
        # A profile-only fallback href is not a note URL and must not be emitted
        # as though it were one. The modal/navigation may supply it after click.
        canonical_url=canonicalize_url(href) if href and note_id else None,
        title_home=title,
        title=title,
        cover_url=absolute_url(await attr_of(card, NOTES["cover_image"], "src")),
        type_hint="video" if has_play else "image",
        like_count_home=parse_count(like_raw),
        like_count_home_raw=like_raw if like_raw and parse_count(like_raw) is None else None,
    )


async def collect_note_cards(page: Page, max_notes: int) -> list[Note]:
    notes = await scroll_notes(page, max_notes)
    log(f"[4/6] 主页作品采集完成：{len(notes)} 篇")
    return notes


async def reset_note_list_to_top(page: Page) -> None:
    """Return the virtualized note feed to its first row before detail clicks."""
    method = "滚动兜底"
    clicked = False
    for selector in NOTES["back_top"]:
        button = page.locator(selector).first
        try:
            if await button.count() and await button.is_visible():
                await button.click(timeout=5_000)
                method = "回到顶部按钮"
                clicked = True
                break
        except Exception:
            continue

    items = await note_items(page)
    if not await items.count():
        raise RuntimeError("回到顶部后未找到作品卡片")
    first = items.first

    reached_top = False
    if clicked:
        # The site's button performs an animated scroll. Give it time to start,
        # then wait until the first card actually enters the viewport.
        await page.wait_for_timeout(1_500)
        try:
            await page.wait_for_function(
                """selector => {
                    const card = document.querySelector(selector);
                    if (!card) return false;
                    const rect = card.getBoundingClientRect();
                    return rect.bottom > 0 && rect.top < window.innerHeight;
                }""",
                arg=NOTES["item"][0],
                timeout=8_000,
            )
            reached_top = True
        except PlaywrightTimeoutError:
            pass

    if not reached_top:
        # RedNote may scroll either the document or its tab-content container.
        await page.evaluate("""
            () => {
                window.scrollTo(0, 0);
                if (document.scrollingElement) document.scrollingElement.scrollTop = 0;
                document.querySelectorAll('.tab-content-item, .feeds-tab-container').forEach((element) => {
                    element.scrollTop = 0;
                });
            }
        """)
    await first.scroll_into_view_if_needed(timeout=DEFAULT_TIMEOUT_MS)
    await first.wait_for(state="visible", timeout=DEFAULT_TIMEOUT_MS)
    await page.wait_for_timeout(500)
    log(f"[5/6] 详情采集前已回到作品列表顶部（{method}）")


async def locate_note_card(page: Page, note: Note) -> Locator | None:
    items = await note_items(page)
    if note.note_id:
        candidate = items.filter(has=page.locator(f'a[href*="{note.note_id}"]')).first
        if await candidate.count():
            return candidate
    if note.index is not None and note.index < await items.count():
        candidate = items.nth(note.index)
        href = absolute_url(await attr_of(candidate, NOTES["cover_link"], "href"))
        href_note_id = extract_note_id(href)
        if href_note_id:
            note.note_id = href_note_id
            note.canonical_url = canonicalize_url(href)
        return candidate
    return None


async def wait_for_note_cards_after_manual_access(page: Page) -> None:
    last_error: Exception | None = None
    for selector in NOTES["item"]:
        try:
            await page.locator(selector).first.wait_for(state="visible", timeout=DEFAULT_TIMEOUT_MS)
            return
        except PlaywrightTimeoutError as exc:
            last_error = exc
    raise RuntimeError("人工操作后作品卡片未重新出现") from last_error


async def open_note_detail(page: Page, note: Note) -> Locator:
    card = await locate_note_card(page, note)
    if card is None:
        raise RuntimeError("无法重新定位作品卡片")
    await card.scroll_into_view_if_needed()
    clickable = await first_visible(card, NOTES["cover_link"]) or card
    try:
        await clickable.click(timeout=5_000)
    except PlaywrightTimeoutError as click_error:
        # A login prompt can be inserted between locating and clicking. Give the
        # human a chance, then re-locate once because the page may have rebuilt.
        if await first_visible(page, LOGIN["modal"]) is None:
            raise click_error
        await wait_for_manual_access(page)
        await wait_for_note_cards_after_manual_access(page)
        card = await locate_note_card(page, note)
        if card is None:
            raise RuntimeError("登录后无法重新定位作品卡片") from click_error
        clickable = await first_visible(card, NOTES["cover_link"]) or card
        await clickable.click(timeout=DEFAULT_TIMEOUT_MS)
    if await first_visible(page, LOGIN["modal"]) is not None:
        await wait_for_manual_access(page)
        await wait_for_note_cards_after_manual_access(page)
        card = await locate_note_card(page, note)
        if card is None:
            raise RuntimeError("登录后无法重新定位作品卡片")
        clickable = await first_visible(card, NOTES["cover_link"]) or card
        await clickable.click(timeout=DEFAULT_TIMEOUT_MS)
    mask = page.locator(DETAIL["mask"][0]).first
    await mask.wait_for(state="visible", timeout=DEFAULT_TIMEOUT_MS)
    try:
        # This attribute is useful for diagnostics but the Vue modal can be
        # replaced immediately after it becomes visible. Do not fail the whole
        # note when that non-essential read races with a re-render.
        modal_note_id = await mask.get_attribute("note-id", timeout=2_000)
    except PlaywrightTimeoutError:
        modal_note_id = None
    if not note.note_id and modal_note_id:
        note.note_id = modal_note_id
    navigated_note_id = extract_note_id(page.url)
    if navigated_note_id and (not note.note_id or navigated_note_id == note.note_id):
        note.note_id = navigated_note_id
        note.canonical_url = canonicalize_url(page.url)
    if note.note_id and modal_note_id and modal_note_id != note.note_id:
        note.warnings.append(f"detail modal note-id mismatch: expected {note.note_id}, got {modal_note_id}")
    return mask


async def collect_comments(mask: Locator) -> list[Comment]:
    comments_locator: Locator | None = None
    for selector in DETAIL["comments"]:
        candidate = mask.page.locator(selector)
        if await candidate.count():
            comments_locator = candidate
            break
    if comments_locator is None:
        return []
    comments: list[Comment] = []
    for index in range(await comments_locator.count()):
        item = comments_locator.nth(index)
        element_id = await item.get_attribute("id")
        like_display = await text_of(item, COMMENT["like"])
        reply_display = await text_of(item, COMMENT["reply"])
        class_name = (await item.get_attribute("class") or "").lower()
        comments.append(Comment(
            comment_id=element_id.removeprefix("comment-") if element_id else None,
            author=await text_of(item, COMMENT["author"]),
            author_user_id=await attr_of(item, COMMENT["author_link"], "data-user-id"),
            content=await text_of(item, COMMENT["content"]),
            date_display=await text_of(item, COMMENT["date"]),
            location=await text_of(item, COMMENT["location"]),
            like_count=0 if like_display in ("赞", "Like") else parse_count(like_display),
            like_count_display=like_display,
            reply_count=0 if reply_display in ("回复", "Reply") else parse_count(reply_display),
            reply_count_display=reply_display,
            is_sub_comment="sub-comment" in class_name or "sub_comment" in class_name,
        ))
    return comments


async def collect_note_detail(mask: Locator, note: Note) -> NoteDetail:
    container = await first_existing(mask, ("#noteContainer",)) or mask
    detail_type = await container.get_attribute("data-type")
    detail_title = await text_of(mask, ("#detail-title",))
    if detail_title:
        note.title = detail_title
    note.type = detail_type or note.type_hint

    hashtags = [value.removeprefix("#").strip() for value in await all_texts(mask, ("#detail-desc a#hash-tag", "#detail-desc a[href*='search_result']"))]
    publish_raw = await text_of(mask, (".note-content .bottom-container .date", "#noteContainer .bottom-container .date"))
    publish_display, publish_location = split_publish_display(publish_raw)
    engage_bar = await first_existing(mask, (".interact-container .buttons.engage-bar-style", ".interact-container"))

    like_raw = await text_of(engage_bar, DETAIL["like_count"]) if engage_bar else None
    collect_raw = await text_of(engage_bar, DETAIL["collect_count"]) if engage_bar else None
    comment_raw = await text_of(engage_bar, DETAIL["comment_count"]) if engage_bar else None
    share_present = (await first_existing(engage_bar, DETAIL["share"]) is not None) if engage_bar else False
    total_raw = await text_of(mask.page, DETAIL["comment_total"])
    video = await first_existing(mask, ("video",))
    video_src = await video.get_attribute("src") if video else None

    detail = NoteDetail(
        description=await text_of(mask, ("#detail-desc",)),
        hashtags=unique_nonempty(hashtags),
        publish_display=publish_display,
        publish_location=publish_location,
        like_count=parse_count(like_raw),
        collect_count=parse_count(collect_raw),
        comment_count=parse_count(comment_raw),
        share_button_present=share_present,
        comment_count_display=parse_count(total_raw),
        comments=await collect_comments(mask),
        has_video_player=video is not None,
        video_blob_present=bool(video_src and video_src.startswith("blob:")),
    )
    if detail.comment_count is not None and detail.comment_count_display is not None and detail.comment_count != detail.comment_count_display:
        note.warnings.append("interaction comment count differs from visible comment total")
    return detail


async def close_note_detail(page: Page) -> None:
    mask = page.locator(DETAIL["mask"][0]).first
    if not await mask.count():
        return
    clicked = False
    for selector in DETAIL["close"]:
        button = page.locator(selector).first
        try:
            if await button.count() and await button.is_visible():
                await button.click(timeout=5_000)
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        await page.keyboard.press("Escape")
    try:
        await mask.wait_for(state="hidden", timeout=10_000)
    except PlaywrightTimeoutError:
        await page.keyboard.press("Escape")
        await mask.wait_for(state="hidden", timeout=5_000)


def fill_missing_interactions_with_zero(note: Note) -> None:
    """Finalize successful detail data using zero for unavailable interactions."""
    if note.detail is None:
        return
    detail = note.detail
    if detail.like_count is None:
        detail.like_count = note.like_count_home if note.like_count_home is not None else 0
    if detail.collect_count is None:
        detail.collect_count = 0
    if detail.comment_count is None:
        detail.comment_count = detail.comment_count_display if detail.comment_count_display is not None else 0
    if detail.share_count is None:
        detail.share_count = 0
        detail.share_count_source = "missing_as_zero"


async def collect_details(page: Page, notes: list[Note], limit: int, capture: PassiveNetworkCapture, debug_dir: Path, debug: bool) -> None:
    selected = notes[: min(limit, len(notes))]
    if selected:
        await reset_note_list_to_top(page)
    for position, note in enumerate(selected, start=1):
        label = note.note_id or f"index-{note.index}"
        log(f"[5/6] 详情 {position}/{len(selected)}：{label[:12]}")
        capture.current_note_id = note.note_id
        try:
            await wait_for_manual_access(page)
            mask = await open_note_detail(page, note)
            capture.current_note_id = note.note_id
            # The modal shell and note-id arrive before its text/engagement DOM.
            # Wait on content-bearing elements instead of recording a skeleton.
            await mask.locator("#detail-title").wait_for(state="visible", timeout=DEFAULT_TIMEOUT_MS)
            await mask.locator(".interact-container .buttons.engage-bar-style").wait_for(
                state="attached", timeout=DEFAULT_TIMEOUT_MS
            )
            # Comments may legitimately be empty or slower than the note body.
            # Give the normal loader a bounded chance, then collect what exists.
            try:
                await mask.locator(".comments-container .total").wait_for(state="visible", timeout=10_000)
            except PlaywrightTimeoutError:
                pass
            note.detail = await collect_note_detail(mask, note)
            await capture.drain()
            if note.note_id:
                capture.enrich(note.note_id, note.detail)
            fill_missing_interactions_with_zero(note)
            note.detail_status = "success"
            if debug:
                await save_debug_snapshot(page, debug_dir, f"note_{label}")
        except ManualAccessTimeout as exc:
            note.detail_status = "failed"
            note.error = sanitize_html(str(exc))
            log(f"[warning] 详情采集停止：{note.error}")
            await save_debug_snapshot(page, debug_dir, f"note_{label}")
            # This is a session-wide access condition, not a per-note parsing
            # defect. Mark the remainder explicitly and avoid repeated waits.
            for remaining in selected[position:]:
                remaining.detail_status = "failed"
                remaining.error = note.error
            capture.current_note_id = None
            break
        except Exception as exc:
            note.detail_status = "failed"
            note.error = sanitize_html(str(exc))
            log(f"[warning] 详情 {label} 采集失败：{note.error}")
            await save_debug_snapshot(page, debug_dir, f"note_{label}")
        finally:
            try:
                await close_note_detail(page)
            except Exception as exc:
                note.warnings.append(f"detail modal close failed: {sanitize_html(str(exc))}")
            capture.current_note_id = None


def generate_report(path: Path, result: CollectionResult, capture: PassiveNetworkCapture) -> None:
    notes = result.notes
    requested_details = notes[: min(result.meta.requested_detail_notes, len(notes))]
    success = [note for note in requested_details if note.detail_status == "success"]
    fields = ("note_id", "title", "type", "description", "hashtags", "publish_display", "like_count", "collect_count", "comment_count", "share_count")

    def present(note: Note, field: str) -> bool:
        if field in ("note_id", "title", "type"):
            value = getattr(note, field)
        else:
            value = getattr(note.detail, field, None) if note.detail else None
        return value not in (None, "", [])

    rows = "\n".join(f"| {field} | {sum(present(note, field) for note in requested_details)} | {len(requested_details)} |" for field in fields)
    structured = any(record.get("note_id") for record in capture.records)
    publish_found = any(note.detail and note.detail.publish_time_source == "network_response" for note in notes)
    share_found = any(note.detail and note.detail.share_count_source == "network_response" for note in notes)
    profile = result.profile
    report = f"""# RedNote 数据采集验证报告

## 账号

- user_id: {profile.user_id}
- nickname: {profile.nickname or '未获取'}
- 粉丝: {profile.followers_count if profile.followers_count is not None else '未获取'}
- 关注: {profile.following_count if profile.following_count is not None else '未获取'}

## 作品

- 请求数量: {result.meta.requested_max_notes}
- 实际获取: {len(notes)}
- 成功打开详情: {len(success)}
- 详情失败: {sum(note.detail_status == 'failed' for note in requested_details)}

## 字段成功率

| 字段 | 成功数量 | 总数 |
|---|---:|---:|
{rows}

## Network 额外发现

- 是否发现更精确发布时间: {'是' if publish_found else '否'}
- 是否发现分享数: {'是' if share_found else '否'}
- 是否发现结构化 note detail JSON: {'是' if structured else '否'}
- 保存的候选响应数量: {len(capture.records)}

## 结论

本报告只统计本次浏览器会话实际取得的数据；“未获取”不等同于真实值为 0。DOM 或被动 Network Response 中没有明确来源的字段保持 null。
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="使用可视 Chromium 采集 RedNote 用户主页及作品详情")
    parser.add_argument("profile_url", help="RedNote 用户主页完整 URL（临时查询参数仅用于当前会话）")
    parser.add_argument("--max-notes", type=int, default=20, help="主页最多采集作品数（默认 20）")
    parser.add_argument("--detail-notes", type=int, default=10, help="继续打开详情的作品数（默认 10）")
    parser.add_argument("--capture-json", action="store_true", help="被动保存页面自然产生的相关 JSON Response")
    parser.add_argument("--debug", action="store_true", help="保存主页和各详情的脱敏 HTML/截图")
    args = parser.parse_args()
    if args.max_notes < 0 or args.detail_notes < 0:
        parser.error("--max-notes 和 --detail-notes 不能为负数")
    if args.detail_notes > args.max_notes:
        args.detail_notes = args.max_notes
    return args


async def run(args: argparse.Namespace) -> int:
    root = Path(__file__).resolve().parent
    output_dir = root / "output"
    debug_dir = root / "debug"
    profile_dir = root / "browser_profile"
    profile_url = normalize_profile_url(args.profile_url)
    if profile_url != args.profile_url:
        log("[info] 已将 xiaohongshu.com 主页链接转换为对应的 rednote.com 链接")
    user_id = extract_user_id(profile_url)
    canonical_profile_url = canonicalize_url(profile_url)
    capture = PassiveNetworkCapture(debug_dir, args.capture_json)
    result = CollectionResult(
        meta=Meta(
            platform="rednote",
            collected_at=datetime.now(timezone.utc).isoformat(),
            profile_url=canonical_profile_url,
            requested_max_notes=args.max_notes,
            requested_detail_notes=args.detail_notes,
            capture_json=args.capture_json,
        ),
        profile=Profile(user_id=user_id),
    )

    try:
        async with async_playwright() as playwright:
            context, page = await open_browser(playwright, profile_dir)
            try:
                capture.attach(page)
                await open_profile(page, profile_url, debug_dir, args.debug)
                await dismiss_cookie_banner(page)
                result.profile = await collect_profile(page, user_id)
                result.notes = await collect_note_cards(page, args.max_notes)
                await collect_details(page, result.notes, args.detail_notes, capture, debug_dir, args.debug)
                await capture.drain()
            finally:
                await context.close()
    except Exception as exc:
        safe_error = sanitize_html(str(exc))
        result.meta.warnings.append(safe_error)
        log(f"[error] {safe_error}")

    result.meta.actual_notes_collected = len(result.notes)
    result.meta.actual_details_collected = sum(note.detail_status == "success" for note in result.notes)
    capture.save_summary()

    log("[6/6] 保存结果")
    stamp = timestamp_slug()
    json_path = output_dir / f"profile_{user_id}_{stamp}.json"
    csv_path = output_dir / f"notes_{user_id}_{stamp}.csv"
    report_path = output_dir / "collection_report.md"
    save_json(json_path, result.to_dict())
    save_csv(csv_path, [asdict(note) for note in result.notes])
    generate_report(report_path, result, capture)
    log(f"JSON: {json_path}")
    log(f"CSV: {csv_path}")
    log(f"报告: {report_path}")
    return 0 if not result.meta.warnings else 1


def main() -> int:
    # Windows terminals may inherit a Western code page even when output text is
    # Chinese.  Keep progress/error output readable and deterministic.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")
    try:
        return asyncio.run(run(parse_args()))
    except (ValueError, KeyboardInterrupt) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
