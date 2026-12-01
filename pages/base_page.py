"""BasePage providing minimal shared SPA helpers using native Playwright locators and expect()."""

import json
from pathlib import Path
from typing import Optional, Union
from playwright.sync_api import Locator, Page, expect

from utils.logger import log_step
from utils.media_manager import MediaManager

TargetType = Union[str, Locator]


class BasePage:
    """Shared foundation for domain Page Objects with overlay-safe actions and full-page screenshots."""

    def __init__(self, page: Page):
        self.page = page

    def _ctx_meta(self) -> tuple[str, str]:
        ctx = MediaManager.get_context()
        if ctx:
            return ctx.run_id, ctx.worker_id
        return "RUN", "main"

    def log(self, message: str, status: str = "INFO") -> None:
        tc_id, worker_id = self._ctx_meta()
        log_step(message, status=status, tc_id=tc_id, worker_id=worker_id, component=self.__class__.__name__)

    def resolve(self, target: TargetType) -> Locator:
        """Accept either a Playwright Locator or selector string."""
        if isinstance(target, Locator):
            return target
        return self.page.locator(target).first

    def capture(self, step_name: str) -> Optional[Path]:
        """Capture a full-page screenshot categorized by page class name."""
        return MediaManager.capture_screenshot(self.page, page_name=self.__class__.__name__, step_name=step_name)

    def navigate(self, url: str, step_name: str = "navigation", timeout: int = 30000) -> None:
        """Navigate to a target URL and capture a full-page screenshot."""
        self.log(f"Navigating to {url}")
        self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        self.capture(step_name)

    def js_click(self, target: TargetType, step_name: Optional[str] = None, timeout: int = 15000) -> None:
        """Click via DOM evaluation to bypass ngx-ui-loader overlays, backdrops, and sticky headers."""
        loc = self.resolve(target)
        loc.wait_for(state="attached", timeout=timeout)
        loc.scroll_into_view_if_needed()
        loc.evaluate("node => node.click()")
        if step_name:
            self.capture(step_name)

    def click(
        self,
        target: TargetType,
        step_name: Optional[str] = None,
        force: bool = False,
        timeout: int = 15000,
    ) -> None:
        """Click an element using native click with JS-click fallback when intercepted by SPA overlays."""
        loc = self.resolve(target)
        loc.wait_for(state="attached", timeout=timeout)
        loc.scroll_into_view_if_needed()
        try:
            loc.click(force=force, timeout=min(timeout, 5000))
        except Exception:
            loc.evaluate("node => node.click()")
        if step_name:
            self.capture(step_name)

    def fill(
        self,
        target: TargetType,
        value: str,
        step_name: Optional[str] = None,
        sequential: bool = False,
        delay_ms: int = 10,
        timeout: int = 15000,
    ) -> None:
        """Fill an input reliably, supporting Tailwind opacity-0 inputs and reactive listeners."""
        loc = self.resolve(target)
        loc.wait_for(state="attached", timeout=timeout)
        loc.scroll_into_view_if_needed()
        text = str(value)
        try:
            loc.click(force=True, timeout=3000)
            if sequential:
                loc.press("Control+A")
                loc.press("Backspace")
                loc.press_sequentially(text, delay=delay_ms)
            else:
                loc.fill(text, force=True, timeout=3000)
        except Exception:
            val_json = json.dumps(text)
            loc.evaluate(
                f"""(node) => {{
                    node.value = {val_json};
                    node.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    node.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    node.dispatchEvent(new Event('blur', {{ bubbles: true }}));
                }}"""
            )
        if step_name:
            self.capture(step_name)

    def set_checkbox(
        self,
        target: TargetType,
        checked: bool = True,
        step_name: Optional[str] = None,
        timeout: int = 10000,
    ) -> None:
        """Set a native or Radix checkbox state without unnecessary toggles."""
        loc = self.resolve(target)
        loc.wait_for(state="attached", timeout=timeout)
        loc.scroll_into_view_if_needed()
        aria_state = loc.get_attribute("aria-checked") or loc.get_attribute("data-state")
        if aria_state is not None:
            is_checked = aria_state in ("true", "checked")
        else:
            is_checked = loc.is_checked()

        if is_checked != checked:
            loc.evaluate("node => node.click()")
            if step_name:
                self.capture(step_name)

    def select_by_label(
        self,
        target: TargetType,
        label: str,
        step_name: Optional[str] = None,
        timeout: int = 12000,
    ) -> None:
        """Select an option from a native <select> element by visible label text."""
        loc = self.resolve(target)
        expect(loc).to_be_attached(timeout=timeout)
        loc.select_option(label=label)
        if step_name:
            self.capture(step_name)
