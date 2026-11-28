"""Master Pytest configuration, parallel worker isolation, tracing, and auto Allure reporting.

NOTE: tests/ runs consume static data from data/*.json only and never read config/.env test data.
"""

import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional
import allure
import pytest
from playwright.sync_api import Browser, Page

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.urls import AppURLs, resolve_urls
from pages.dashboard_page import DashboardPage
from pages.login_page import LoginPage
from pages.lumpsum_config_page import LumpsumConfigPage
from pages.payment_page import PaymentPage
from utils.allure_helper import (
    attach_file_to_allure,
    attach_text_to_allure,
    clean_allure_results,
    generate_allure_report,
)
from utils.logger import (
    archive_old_logs,
    attach_api_logger,
    get_active_api_log_path,
    get_active_execution_log_path,
    init_run_logging,
    log_outcome,
    log_step,
)
from utils.media_manager import MediaManager
from utils.trace_manager import TraceManager


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register domain-agnostic environment and timeout CLI flags."""
    group = parser.getgroup("framework")
    group.addoption(
        "--env",
        action="store",
        default="UAT",
        choices=["UAT", "PROD", "uat", "prod"],
        help="Target application environment (UAT or PROD). Defaults to UAT.",
    )
    group.addoption(
        "--action-timeout",
        action="store",
        type=int,
        default=20000,
        help="Default Playwright action timeout in milliseconds (default: 20000).",
    )


def _is_master_node(config: pytest.Config) -> bool:
    return not hasattr(config, "workerinput")


def _worker_id(config: pytest.Config) -> str:
    workerinput = getattr(config, "workerinput", None)
    if isinstance(workerinput, dict):
        return str(workerinput.get("workerid", "gw"))
    return "master"


def _is_collect_only(config: pytest.Config) -> bool:
    return bool(getattr(config.option, "collectonly", False))


def pytest_configure(config: pytest.Config) -> None:
    """Archive historical logs and initialize run-level logging/Allure dirs once on master."""
    if _is_master_node(config) and not _is_collect_only(config):
        moved = archive_old_logs()
        init_run_logging(run_prefix="execution")
        clean_allure_results()
        log_step(
            f"Pytest session initialized (archived {moved} old log file(s)) | env={config.getoption('--env').upper()}",
            status="INFO",
            tc_id="SESSION",
            worker_id="master",
            component="Conftest",
        )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Compile Allure HTML report automatically once all parallel workers finish."""
    if _is_master_node(session.config) and not _is_collect_only(session.config):
        report_index = generate_allure_report()
        log_step(
            f"Allure HTML report generated automatically: {report_index} (exitstatus={exitstatus})",
            status="INFO",
            tc_id="SESSION",
            worker_id="master",
            component="Conftest",
        )


@pytest.fixture(scope="session")
def target_env(request: pytest.FixtureRequest) -> str:
    """Return active environment name (UAT or PROD)."""
    return str(request.config.getoption("--env")).strip().upper()


@pytest.fixture(scope="session")
def urls(target_env: str) -> AppURLs:
    """Provide centralized URL configuration for the active environment."""
    return resolve_urls(env=target_env)


@pytest.fixture(scope="session")
def action_timeout_ms(request: pytest.FixtureRequest) -> int:
    """Return Playwright action timeout in milliseconds."""
    return int(request.config.getoption("--action-timeout"))


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: Dict) -> Dict:
    """Disable emulated fixed viewport for real maximized desktop dimensions (no screen recording)."""
    return {
        **browser_context_args,
        "no_viewport": True,
        "ignore_https_errors": True,
    }


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: Dict) -> Dict:
    """Ensure browser maximizes cleanly when headed and supports visual debugging flags."""
    existing_args = list(browser_type_launch_args.get("args", []))
    if "--start-maximized" not in existing_args:
        existing_args.append("--start-maximized")
    return {
        **browser_type_launch_args,
        "args": existing_args,
    }


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    """Capture phase outcomes (PASS, FAIL, ERROR, TIMEOUT) cleanly on the test item."""
    outcome = yield
    rep = outcome.get_result()
    reports = getattr(item, "_outcome_reports", {})
    reports[rep.when] = (rep, call.excinfo)
    setattr(item, "_outcome_reports", reports)


def _classify_outcome(item: pytest.Item) -> tuple[str, str]:
    """Classify final outcome into PASS, FAIL, ERROR, or TIMEOUT with summary details."""
    reports = getattr(item, "_outcome_reports", {})
    setup_entry = reports.get("setup")
    call_entry = reports.get("call")
    teardown_entry = reports.get("teardown")

    for phase_name, entry in (("setup", setup_entry), ("call", call_entry), ("teardown", teardown_entry)):
        if not entry:
            continue
        rep, excinfo = entry
        if rep.failed:
            exc_name = excinfo.typename if excinfo else ""
            rep_text = str(rep.longrepr or "")
            if "Timeout" in exc_name or "TimeoutError" in rep_text or "Failed: Timeout" in rep_text:
                return "TIMEOUT", rep_text.splitlines()[-1] if rep_text else "Timed out"
            if phase_name in ("setup", "teardown"):
                return "ERROR", rep_text.splitlines()[-1] if rep_text else f"{phase_name} error"
            if exc_name == "AssertionError" or "AssertionError" in rep_text:
                return "FAIL", rep_text.splitlines()[-1] if rep_text else "Assertion failed"
            return "ERROR", rep_text.splitlines()[-1] if rep_text else "Execution error"

    if call_entry and call_entry[0].skipped:
        return "SKIPPED", "Test skipped"
    return "PASS", ""


def _resolve_tc_id(request: pytest.FixtureRequest) -> str:
    callspec = getattr(request.node, "callspec", None)
    if callspec and "case" in callspec.params and isinstance(callspec.params["case"], dict):
        tc_id = callspec.params["case"].get("tc_id")
        if tc_id:
            return str(tc_id)
    return request.node.name


@pytest.fixture
def app_page(
    browser: Browser,
    browser_context_args: Dict,
    request: pytest.FixtureRequest,
    action_timeout_ms: int,
) -> Page:
    """Isolated per-test Playwright Page with tracing, API logging, screenshots, and Allure attachments."""
    tc_id = _resolve_tc_id(request)
    attempt = int(getattr(request.node, "execution_count", 1))
    worker_id = _worker_id(request.config)

    media_ctx = MediaManager.start_context(
        mode="tests",
        run_id=tc_id,
        attempt=attempt,
        worker_id=worker_id,
    )

    context = browser.new_context(**browser_context_args)
    TraceManager.start(context)
    pw_page = context.new_page()
    pw_page.set_default_timeout(action_timeout_ms)
    pw_page.set_default_navigation_timeout(max(action_timeout_ms, 30000))
    attach_api_logger(pw_page, tc_id=tc_id, worker_id=worker_id)

    log_step(
        f"Starting test attempt={attempt}",
        status="INFO",
        tc_id=tc_id,
        worker_id=worker_id,
        component="PytestFixture",
    )
    started = time.perf_counter()

    try:
        yield pw_page
    finally:
        duration_s = time.perf_counter() - started
        outcome, details = _classify_outcome(request.node)

        if outcome != "PASS" and not pw_page.is_closed():
            MediaManager.capture_screenshot(
                pw_page,
                page_name="Failure",
                step_name=f"FINAL_{outcome}",
                is_final=True,
            )

        trace_path: Optional[Path] = TraceManager.stop_and_save(
            context,
            mode="tests",
            run_id=tc_id,
            outcome=outcome,
            attempt=attempt,
            worker_id=worker_id,
        )

        # Attach full-page screenshots, trace archive, and log locations to Allure
        for shot in media_ctx.captured_files:
            attach_file_to_allure(shot, f"{shot.parent.name}/{shot.name}", allure.attachment_type.PNG)
        if trace_path:
            attach_file_to_allure(trace_path, f"Trace ({trace_path.name})", allure.attachment_type.ZIP)

        attach_text_to_allure(
            "\n".join(
                [
                    f"tc_id={tc_id}",
                    f"outcome={outcome}",
                    f"attempt={attempt}",
                    f"worker_id={worker_id}",
                    f"duration_s={duration_s:.2f}",
                    f"execution_log={get_active_execution_log_path()}",
                    f"api_log={get_active_api_log_path()}",
                    f"trace_zip={trace_path or 'N/A'}",
                ]
            ),
            name="Execution Artifacts",
        )

        try:
            pw_page.close()
        except Exception:
            pass
        try:
            context.close()
        except Exception:
            pass

        log_outcome(
            tc_id=tc_id,
            outcome=outcome,
            attempt=attempt,
            duration_s=duration_s,
            worker_id=worker_id,
            details=details,
        )
        MediaManager.clear_context()


@pytest.fixture
def lumpsum_config_page(app_page: Page, urls: AppURLs, case: Dict[str, Any]) -> LumpsumConfigPage:
    """Authenticate, navigate via Dashboard -> Transact -> Lumpsum, and ready DIY config page."""
    inputs = case["inputs"]
    login_page = LoginPage(app_page)
    dashboard_page = DashboardPage(app_page)
    lumpsum_page = LumpsumConfigPage(app_page)

    login_page.open(urls.login_url)
    login_page.login(str(inputs["pan"]), str(inputs["otp"]))

    dashboard_page.initiate_lumpsum_journey()

    scheme_slug = str(inputs.get("scheme_slug", "AEF"))
    scheme_code = str(inputs.get("scheme_code", "51Z"))
    lumpsum_page.ensure_on_scheme_page(urls.lumpsum_config_url(scheme_slug, scheme_code), scheme_code)
    lumpsum_page.select_lumpsum_tab()
    return lumpsum_page


@pytest.fixture
def payment_page(lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any]) -> PaymentPage:
    """Complete Lumpsum Config + confirmation OTP to arrive on the /payment preview page."""
    inputs = case["inputs"]
    lumpsum_config_page.configure_and_submit(
        amount=str(inputs["amount"]),
        folio_number=str(inputs.get("folio_number", "")),
        otp=str(inputs.get("confirm_otp") or inputs["otp"]),
    )

    page_obj = PaymentPage(lumpsum_config_page.page)
    page_obj.expect_on_payment_page()
    return page_obj
