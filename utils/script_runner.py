"""Context manager orchestrating visual slow-motion scripts/ runs with full observability."""

import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional
from playwright.sync_api import Browser, BrowserContext, Page, Playwright, TimeoutError as PlaywrightTimeoutError, sync_playwright

from config.urls import AppURLs, resolve_urls
from utils.allure_helper import (
    clean_allure_results,
    generate_allure_report,
    write_script_allure_result,
)
from utils.env_config import ScriptEnvData, load_script_env
from utils.logger import (
    archive_old_logs,
    attach_api_logger,
    get_active_api_log_path,
    get_active_execution_log_path,
    init_run_logging,
    log_outcome,
    log_step,
)
from utils.media_manager import MediaContext, MediaManager
from utils.trace_manager import TraceManager


class ScriptRunner:
    """Lifecycle wrapper for standalone visual headed scripts in scripts/.

    Provides:
    - Log rotation to logs/history/ and step + /api network logging
    - config/.env test data strictly for scripts/
    - Maximized headed Chromium with slow_mo (NO screen recording)
    - Date & page-wise full-page screenshots
    - Automatic Playwright trace .zip creation for PASS/FAIL/ERROR/TIMEOUT
    - Automatic Allure results + HTML report generation on exit
    """

    def __init__(
        self,
        script_name: str,
        env_override: Optional[str] = None,
        headless_override: Optional[bool] = None,
        clean_reports: bool = True,
    ):
        self.script_name = script_name
        self.clean_reports = clean_reports
        self.env_data: ScriptEnvData = load_script_env()
        self.headless = self.env_data.headless if headless_override is None else headless_override
        target_env = env_override or self.env_data.env
        self.urls: AppURLs = resolve_urls(
            env=target_env,
            base_url_override=self.env_data.base_url if not env_override else None,
            simulator_url_override=self.env_data.simulator_url,
        )
        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._media_ctx: Optional[MediaContext] = None
        self._start_perf: float = 0.0
        self._start_epoch_ms: int = 0
        self._steps: List[Dict[str, Any]] = []
        self._extra_params: Dict[str, str] = {}

    def add_param(self, key: str, value: Any) -> None:
        self._extra_params[str(key)] = str(value)

    def record_step(self, name: str, status: str = "PASS") -> None:
        now_ms = int(time.time() * 1000)
        self._steps.append({"name": name, "status": status, "start": now_ms, "stop": now_ms})
        log_step(name, status=status, tc_id=self.script_name, worker_id="script", component=self.script_name)

    def __enter__(self) -> "ScriptRunner":
        archive_old_logs()
        init_run_logging(run_prefix=f"execution_{self.script_name}")
        if self.clean_reports:
            clean_allure_results()

        self._start_perf = time.perf_counter()
        self._start_epoch_ms = int(time.time() * 1000)
        self._media_ctx = MediaManager.start_context(
            mode="scripts",
            run_id=self.script_name,
            attempt=1,
            worker_id="script",
        )

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=self.headless,
            slow_mo=self.env_data.slow_mo,
            args=["--start-maximized"],
        )
        # Screen recording intentionally omitted per project specification.
        self.context = self._browser.new_context(
            no_viewport=True,
            ignore_https_errors=True,
        )
        TraceManager.start(self.context)
        self.page = self.context.new_page()
        self.page.set_default_timeout(self.env_data.timeout_ms)
        attach_api_logger(self.page, tc_id=self.script_name, worker_id="script")

        log_step(
            f"Started visual script ({self.urls.env}) | headless={self.headless} | slow_mo={self.env_data.slow_mo}ms",
            status="INFO",
            tc_id=self.script_name,
            worker_id="script",
            component="ScriptRunner",
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        stop_epoch_ms = int(time.time() * 1000)
        duration_s = time.perf_counter() - self._start_perf

        error_msg = ""
        error_trace = ""
        if exc_type is None:
            outcome = "PASS"
        elif issubclass(exc_type, (PlaywrightTimeoutError, TimeoutError)):
            outcome = "TIMEOUT"
            error_msg = str(exc_val)
            error_trace = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
        elif issubclass(exc_type, AssertionError):
            outcome = "FAIL"
            error_msg = str(exc_val)
            error_trace = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
        else:
            outcome = "ERROR"
            error_msg = str(exc_val)
            error_trace = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))

        if outcome != "PASS" and self.page and not self.page.is_closed():
            MediaManager.capture_screenshot(
                self.page,
                page_name="Failure",
                step_name=f"FINAL_{outcome}",
                is_final=True,
            )

        trace_path: Optional[Path] = None
        if self.context:
            trace_path = TraceManager.stop_and_save(
                self.context,
                mode="scripts",
                run_id=self.script_name,
                outcome=outcome,
                attempt=1,
                worker_id="script",
            )
            try:
                self.context.close()
            except Exception:
                pass

        if self._browser:
            try:
                self._browser.close()
            except Exception:
                pass

        if self._pw:
            try:
                self._pw.stop()
            except Exception:
                pass

        log_outcome(
            tc_id=self.script_name,
            outcome=outcome,
            attempt=1,
            duration_s=duration_s,
            worker_id="script",
            details=error_msg,
        )

        shots = self._media_ctx.captured_files if self._media_ctx else []
        params = {
            "env": self.urls.env,
            "headless": str(self.headless),
            "slow_mo_ms": str(self.env_data.slow_mo),
            **self._extra_params,
        }
        write_script_allure_result(
            script_name=self.script_name,
            outcome=outcome,
            start_epoch_ms=self._start_epoch_ms,
            stop_epoch_ms=stop_epoch_ms,
            steps=self._steps,
            parameters=params,
            screenshots=shots,
            trace_path=trace_path,
            execution_log=get_active_execution_log_path(),
            api_log=get_active_api_log_path(),
            error_message=error_msg,
            error_trace=error_trace,
        )
        report_index = generate_allure_report()
        log_step(
            f"Allure report generated at: {report_index}",
            status="INFO",
            tc_id=self.script_name,
            worker_id="script",
            component="ScriptRunner",
        )
        MediaManager.clear_context()
        return False
