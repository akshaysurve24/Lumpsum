"""Playwright Trace Viewer manager producing .zip trace archives for all outcomes."""

import re
from datetime import datetime
from pathlib import Path
from typing import Optional
from playwright.sync_api import BrowserContext

from utils.logger import log_step

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TRACES_ROOT = PROJECT_ROOT / "traces"


def _sanitize(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", (value or "").strip()).strip("_") or "run"


class TraceManager:
    """Starts and stops Playwright tracing, automatically saving .zip files for PASS/FAIL/ERROR/TIMEOUT."""

    @staticmethod
    def start(context: BrowserContext) -> bool:
        """Start Playwright tracing with screenshots, DOM snapshots, and sources enabled."""
        try:
            context.tracing.start(screenshots=True, snapshots=True, sources=True)
            return True
        except Exception:
            return False

    @staticmethod
    def stop_and_save(
        context: BrowserContext,
        mode: str,
        run_id: str,
        outcome: str = "PASS",
        attempt: int = 1,
        worker_id: str = "main",
    ) -> Optional[Path]:
        """Stop tracing and save a .zip trace file regardless of outcome (PASS/FAIL/ERROR/TIMEOUT)."""
        safe_id = _sanitize(run_id)
        norm_outcome = outcome.upper() if outcome else "ERROR"
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")

        if mode == "tests":
            out_dir = TRACES_ROOT / "tests"
            filename = f"{safe_id}_attempt{attempt}_{norm_outcome}_{worker_id}_{ts}.zip"
        else:
            date_folder = datetime.now().strftime("%Y-%m-%d")
            out_dir = TRACES_ROOT / "scripts" / date_folder
            filename = f"{safe_id}_{norm_outcome}_{ts}.zip"

        out_dir.mkdir(parents=True, exist_ok=True)
        trace_path = out_dir / filename

        try:
            context.tracing.stop(path=str(trace_path))
            log_step(
                f"Saved trace zip: {trace_path.relative_to(PROJECT_ROOT)}",
                status="INFO",
                tc_id=run_id,
                worker_id=worker_id,
                component="TraceManager",
            )
            return trace_path
        except Exception as exc:
            log_step(
                f"Could not save trace zip: {exc}",
                status="ERROR",
                tc_id=run_id,
                worker_id=worker_id,
                component="TraceManager",
            )
            return None
