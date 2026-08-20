#!/usr/bin/env python3
"""Collect one user-confirmed RedNote publication using the shared detail parser."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from playwright.async_api import TimeoutError as PlaywrightTimeoutError, async_playwright

from collect_rednote import (
    PassiveNetworkCapture,
    collect_note_detail,
    dismiss_cookie_banner,
    open_browser,
    save_debug_snapshot,
    wait_for_manual_access,
)
from models import Note
from utils import canonicalize_url, extract_note_id


ROOT = Path(__file__).resolve().parent


async def collect(url: str, output: Path) -> None:
    canonical = canonicalize_url(url)
    note_id = extract_note_id(canonical)
    debug_dir = ROOT / "debug" / "publication"
    async with async_playwright() as playwright:
        context, page = await open_browser(playwright, ROOT / "browser_profile")
        capture = PassiveNetworkCapture(debug_dir, enabled=True)
        capture.current_note_id = note_id
        capture.attach(page)
        try:
            print("[publication:opening] 正在打开作品页面", flush=True)
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            await dismiss_cookie_banner(page)
            await wait_for_manual_access(page)
            try:
                await page.locator("#detail-title").first.wait_for(state="visible", timeout=30_000)
                await page.locator(".interact-container").first.wait_for(state="attached", timeout=30_000)
            except PlaywrightTimeoutError as exc:
                await save_debug_snapshot(page, debug_dir, f"publication_{note_id or 'unknown'}")
                raise RuntimeError("作品详情没有正常加载，可能需要登录或链接暂时不可访问") from exc
            print("[publication:reading] 正在读取互动数据", flush=True)
            note = Note(note_id=note_id, canonical_url=canonical)
            root = page.locator("body")
            detail = await collect_note_detail(root, note)
            await capture.drain()
            if note_id:
                capture.enrich(note_id, detail)
            container = page.locator("#noteContainer").first
            note.type = await container.get_attribute("data-type") if await container.count() else None
            payload = {
                "canonical_url": canonical,
                "platform_note_id": note_id,
                "title": note.title,
                "description": detail.description,
                "hashtags": detail.hashtags,
                "publish_display": detail.publish_display,
                "content_type": note.type,
                "like_count": detail.like_count,
                "collect_count": detail.collect_count,
                "comment_count": detail.comment_count,
                "share_count": detail.share_count,
                "collected_at": datetime.now(timezone.utc).isoformat(),
            }
            print("[publication:saving] 正在保存数据快照", flush=True)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            await capture.drain()
            capture.save_summary()
            await context.close()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="采集一条已登记的小红书作品数据")
    parser.add_argument("url")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        asyncio.run(collect(args.url, args.output))
        return 0
    except Exception as exc:
        print(f"[publication:error] {exc}", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
