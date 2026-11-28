"""Full-page screenshot manager for tests/ (TC_ID) and scripts/ (date & page-wise).

Screen recording is intentionally excluded from this project per specification.
"""

import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from playwright.sync_api import Page

from utils.logger import log_step

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCREENSHOTS_ROOT = PROJECT_ROOT / "screenshots"


def _sanitize_name(value: str, fallback: str = "unknown") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (value or "").strip()).strip("_")
    return cleaned or fallback


@dataclass
class MediaContext:
    """Tracks screenshot destination and captured evidence for the active test or script."""

    mode: str  # "tests" or "scripts"
    run_id: str  # TC_ID for tests/, script name for scripts/
    attempt: int = 1
    worker_id: str = "main"
    date_folder: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    captured_files: List[Path] = field(default_factory=list)


_ACTIVE_MEDIA_CONTEXT: ContextVar[Optional[MediaContext]] = ContextVar("active_media_context", default=None)


class MediaManager:
    """Manages full-page Playwright screenshots with CSS animations disabled."""

    @staticmethod
    def start_context(
        mode: str,
        run_id: str,
        attempt: int = 1,
        worker_id: str = "main",
    ) -> MediaContext:
        """Bind a MediaContext for the current test or visual script execution."""
        ctx = MediaContext(
            mode=mode,
            run_id=_sanitize_name(run_id),
            attempt=attempt,
            worker_id=worker_id,
        )
        _ACTIVE_MEDIA_CONTEXT.set(ctx)
        return ctx

    @staticmethod
    def get_context() -> Optional[MediaContext]:
        return _ACTIVE_MEDIA_CONTEXT.get()

    @staticmethod
    def clear_context() -> None:
        _ACTIVE_MEDIA_CONTEXT.set(None)

    @staticmethod
    def _resolve_target_dir(ctx: Optional[MediaContext], page_name: str) -> Path:
        safe_page = _sanitize_name(page_name, "Page")
        if ctx is None:
            today = datetime.now().strftime("%Y-%m-%d")
            return SCREENSHOTS_ROOT / "scripts" / today / "adhoc" / safe_page
        if ctx.mode == "tests":
            return SCREENSHOTS_ROOT / "tests" / ctx.run_id / safe_page
        return SCREENSHOTS_ROOT / "scripts" / ctx.date_folder / ctx.run_id / safe_page

    @classmethod
    def capture_screenshot(
        cls,
        page: Page,
        page_name: str,
        step_name: str,
        is_final: bool = False,
    ) -> Optional[Path]:
        """Capture a full-page unblurred screenshot (animations disabled) into the structured folder."""
        if page is None or page.is_closed():
            return None

        ctx = cls.get_context()
        target_dir = cls._resolve_target_dir(ctx, page_name)
        target_dir.mkdir(parents=True, exist_ok=True)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        safe_step = _sanitize_name(step_name, "step")
        if ctx and ctx.mode == "tests":
            prefix = f"{ctx.run_id}_attempt{ctx.attempt}_"
            filename = f"{prefix}{safe_step}_{ts}.png"
        else:
            date_prefix = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")[:-3]
            filename = f"{safe_step}_{date_prefix}.png"

        dest = target_dir / filename
        try:
            page.screenshot(path=str(dest), full_page=True, animations="disabled")
        except Exception:
            try:
                if not page.is_closed():
                    page.screenshot(path=str(dest), animations="disabled")
                else:
                    return None
            except Exception:
                return None

        if ctx is not None:
            ctx.captured_files.append(dest)
            log_step(
                f"Captured screenshot: {dest.relative_to(PROJECT_ROOT)}",
                status="INFO",
                tc_id=ctx.run_id,
                worker_id=ctx.worker_id,
                component=page_name,
            )
        return dest
