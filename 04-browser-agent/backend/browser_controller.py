"""Browser controller using Playwright with multi-strategy element location.

Algorithm highlights:
- Multi-strategy element location: visible text → aria-label → CSS → XPath
- Automatic wait with smart timeout and retry
- Viewport screenshot with optimization
- DOM tree summarization for LLM context
"""

from __future__ import annotations

import base64
import io
import re
import time
from loguru import logger
from playwright.async_api import async_playwright, Page, Browser

from models import BrowserAction, ActionType, StepResult
from dom_summarizer import summarize_dom


class BrowserController:
    """Manages browser lifecycle and executes actions."""

    def __init__(self, headless: bool = True):
        self.headless = headless
        self._browser: Browser | None = None
        self._page: Page | None = None

    async def start(self):
        p = await async_playwright().start()
        self._browser = await p.chromium.launch(
            headless=self.headless,
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        context = await self._browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        )
        self._page = await context.new_page()
        logger.info("Browser started (headless={})", self.headless)

    async def stop(self):
        if self._browser:
            await self._browser.close()
            logger.info("Browser stopped")

    async def execute(self, action: BrowserAction) -> StepResult:
        """Execute a single browser action and capture result."""
        assert self._page is not None
        logger.info("Executing: {} {} {}", action.action, action.selector or "", action.value or "")

        try:
            if action.action == ActionType.navigate:
                await self._page.goto(action.url or action.value or "", wait_until="domcontentloaded", timeout=15000)
            elif action.action == ActionType.click:
                el = await self._locate_element(action.selector or "")
                await el.click()
            elif action.action == ActionType.type:
                el = await self._locate_element(action.selector or "")
                await el.click()
                await el.fill("")
                await el.type(action.value or "", delay=20)
            elif action.action == ActionType.select:
                el = await self._locate_element(action.selector or "")
                await el.select_option(action.value or "")
            elif action.action == ActionType.scroll:
                delta = int(action.value or "300")
                await self._page.evaluate(f"window.scrollBy(0, {delta})")
                await self._page.wait_for_timeout(500)
            elif action.action == ActionType.extract:
                text = await self._page.evaluate("document.body.innerText")
                action = BrowserAction(action=ActionType.extract, description="Extract page text")
                return await self._capture_state(success=True, extracted_text=text[:2000])
            elif action.action == ActionType.screenshot:
                pass  # Captured in _capture_state
            elif action.action == ActionType.wait:
                await self._page.wait_for_timeout(int(action.value or "2000"))
            elif action.action == ActionType.done:
                return await self._capture_state(success=True)
            else:
                return await self._capture_state(success=False, error=f"Unknown action: {action.action}")

            # Small stabilization delay
            await self._page.wait_for_timeout(500)
            return await self._capture_state(success=True)

        except Exception as e:
            logger.error("Action failed: {}", e)
            return await self._capture_state(success=False, error=str(e))

    async def _locate_element(self, selector: str):
        """Multi-strategy element location with retry."""
        assert self._page is not None

        # Strategy 1: Try as-is (CSS or built selector)
        strategies = [
            (f"text={selector}", "visible text"),
            (selector, "css/xpath"),
        ]

        # If selector doesn't look like CSS, try text match
        if not re.match(r'^[#\.\[a-zA-Z]', selector):
            strategies.insert(0, (f"text={selector}", "text exact"))

        last_error = None
        for s, name in strategies:
            try:
                el = await self._page.wait_for_selector(s, timeout=3000, state="visible")
                if el:
                    logger.info("Located element via {}: {}", name, s[:60])
                    return el
            except Exception as e:
                last_error = e
                continue

        raise last_error or Exception(f"Cannot locate: {selector}")

    async def _capture_state(
        self, success: bool, error: str | None = None, extracted_text: str | None = None
    ) -> StepResult:
        """Capture current page state (screenshot, DOM, URL, title)."""
        assert self._page is not None

        # Screenshot
        screenshot_b64 = None
        try:
            screenshot = await self._page.screenshot(type="jpeg", quality=60)
            screenshot_b64 = base64.b64encode(screenshot).decode()
        except Exception as e:
            logger.warning("Screenshot failed: {}", e)

        # DOM summary
        dom_summary = ""
        try:
            html = await self._page.content()
            dom_summary = summarize_dom(html)
        except Exception as e:
            logger.warning("DOM summary failed: {}", e)

        return StepResult(
            action_taken=BrowserAction(action=ActionType.done, description=""),
            success=success,
            screenshot_base64=screenshot_b64,
            page_url=self._page.url,
            page_title=await self._page.title(),
            dom_summary=dom_summary,
            extracted_text=extracted_text,
            error=error,
        )
