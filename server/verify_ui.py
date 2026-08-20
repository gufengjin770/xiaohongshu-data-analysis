"""Headless route and UI acceptance check for an already running dashboard."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright


ROUTES = [
    ("/social-radar", "今日工作台", "/social-radar"),
    ("/account-audit", "账号自查", "/account-audit"),
    ("/hot-radar", "热点播报", "/hot-radar"),
    ("/ideas", "选题中心", "/ideas"),
    ("/data-review", "数据复盘", "/data-review"),
]


async def verify(port: int) -> None:
    root = Path(__file__).resolve().parent.parent
    base_url = f"http://127.0.0.1:{port}"
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
        errors: list[str] = []
        checks: list[dict[str, object]] = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        for path, heading, active_href in ROUTES:
            response = await page.goto(base_url + path, wait_until="networkidle")
            await page.get_by_role("heading", name=heading, exact=True).wait_for()
            nav_class = await page.locator(f'a[href="{active_href}"]').first.get_attribute("class") or ""
            checks.append({
                "path": path,
                "status": response.status if response else None,
                "heading": heading,
                "active": "text-brand" in nav_class and "font-semibold" in nav_class,
            })
            if path == "/social-radar":
                await page.screenshot(path=root / "debug" / "home_verification.png", full_page=True)

        ideas_response = await page.request.get(base_url + "/api/ideas")
        ideas = (await ideas_response.json()).get("items", [])
        if not ideas:
            raise RuntimeError("没有可用于验证内容创作的真实选题")
        idea = ideas[0]
        path = f"/content-create?idea_id={idea['id']}"
        response = await page.goto(base_url + path, wait_until="networkidle")
        await page.get_by_role("heading", name="内容创作", exact=True).wait_for()
        await page.get_by_text(idea["title"], exact=True).first.wait_for()
        nav_class = await page.locator('a[href="/content-create"]').first.get_attribute("class") or ""
        checks.append({
            "path": path,
            "status": response.status if response else None,
            "heading": "内容创作",
            "idea_id": idea["id"],
            "idea_title": idea["title"],
            "active": "text-brand" in nav_class and "font-semibold" in nav_class,
        })
        await page.screenshot(path=root / "debug" / "content_create_verification.png", full_page=True)

        print(json.dumps({"checks": checks, "page_errors": errors}, ensure_ascii=False))
        await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8789)
    args = parser.parse_args()
    asyncio.run(verify(args.port))
