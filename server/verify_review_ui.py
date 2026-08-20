"""Browser acceptance check for the publication and review loop."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright


async def verify(port: int, publication_id: str, child_idea_id: str, published_idea_id: str) -> None:
    root = Path(__file__).resolve().parent.parent
    base = f"http://127.0.0.1:{port}"
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page(viewport={"width": 1440, "height": 1000})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        response = await page.goto(f"{base}/data-review?publication_id={publication_id}", wait_until="networkidle")
        await page.get_by_role("heading", name="数据复盘", exact=True).wait_for()
        await page.get_by_text("作品复盘", exact=True).wait_for()
        await page.get_by_text("互动增长", exact=True).wait_for()
        await page.get_by_text("强烈值得复刻", exact=True).first.wait_for()
        await page.get_by_text("人工录入", exact=False).first.wait_for()
        await page.screenshot(path=root / "debug" / "data_review_verification.png", full_page=True)

        await page.goto(f"{base}/ideas?idea_id={child_idea_id}", wait_until="networkidle")
        await page.get_by_role("button", name="来源研究", exact=True).click()
        await page.get_by_text("来源：数据复盘", exact=True).wait_for()
        child_title = await page.locator("aside h2").first.inner_text()

        await page.goto(f"{base}/content-create?idea_id={child_idea_id}", wait_until="networkidle")
        await page.get_by_role("heading", name="内容创作", exact=True).wait_for()
        await page.get_by_text(child_title, exact=True).first.wait_for()

        await page.goto(f"{base}/content-create?idea_id={published_idea_id}", wait_until="networkidle")
        await page.get_by_text("补登记发布链接", exact=True).wait_for()
        await page.get_by_text("补登记发布链接", exact=True).click()
        await page.get_by_role("heading", name="确认发布", exact=True).wait_for()

        print(json.dumps({
            "data_review_status": response.status if response else None,
            "publication_id": publication_id,
            "child_idea_id": child_idea_id,
            "child_title": child_title,
            "publication_modal": True,
            "page_errors": errors,
        }, ensure_ascii=False))
        await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8789)
    parser.add_argument("--publication-id", required=True)
    parser.add_argument("--child-idea-id", required=True)
    parser.add_argument("--published-idea-id", required=True)
    args = parser.parse_args()
    asyncio.run(verify(args.port, args.publication_id, args.child_idea_id, args.published_idea_id))
