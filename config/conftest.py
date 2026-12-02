"""Master Pytest configuration, parallel worker isolation, tracing, and auto Allure reporting.

Loaded globally via `addopts = -p config.conftest` in pytest.ini so every suite under
tests/ shares CLI flags, browser isolation, observability, and authenticated page fixtures.
NOTE: tests/ runs consume static data from data/*.json only and never read config/.env test data.
"""

import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
import allure
import pytest
from playwright.sync_api import Browser, Page, Playwright

# Ensure repo-root packages (config/, pages/, utils/) import cleanly regardless of invocation cwd.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.browser_config import (
    BROWSER_MODES,
    BrowserPool,
    assign_browsers_for_items,
    browser_display_name,
    normalize_browser_mode,
)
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
    # Consumed by session fixtures (`target_env`, `urls`, `action_timeout_ms`) across all test suites.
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
    group.addoption(
        "--browser-mode",
        action="store",
        default="alternate",
        choices=list(BROWSER_MODES),
        help="Browser selection mode for tests/: alternate (Chrome/Edge, default), chrome, chromium, or edge.",
    )


def _is_master_node(config: pytest.Config) -> bool:
    # Under pytest-xdist (-n 4 / -n auto), worker processes carry `workerinput`; master does not.
    return not hasattr(config, "workerinput")


def _worker_id(config: pytest.Config) -> str:
    # Tags logs and trace filenames in `app_page` with `gw0`, `gw1`, etc. (or `master` when serial).
    workerinput = getattr(config, "workerinput", None)
    if isinstance(workerinput, dict):
        return str(workerinput.get("workerid", "gw"))
    return "master"


def _is_collect_only(config: pytest.Config) -> bool:
    # Prevents `--collect-only` dry runs from archiving logs or wiping previous Allure results.
    return bool(getattr(config.option, "collectonly", False))


def pytest_configure(config: pytest.Config) -> None:
    """Archive historical logs and initialize run-level logging/Allure dirs once on master."""
    # Runs on master only so parallel xdist workers never overwrite/archive logs mid-session.
    if _is_master_node(config) and not _is_collect_only(config):
        moved = archive_old_logs()
        init_run_logging(run_prefix="execution")
        clean_allure_results()
        mode = normalize_browser_mode(config.getoption("--browser-mode"))
        log_step(
            (
                f"Pytest session initialized (archived {moved} old log file(s)) "
                f"| env={config.getoption('--env').upper()} | browser_mode={mode}"
            ),
            status="INFO",
            tc_id="SESSION",
            worker_id="master",
            component="Conftest",
        )


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(session: pytest.Session, config: pytest.Config, items: List[pytest.Item]) -> None:
    """Assign Chrome/Edge deterministically across tests/ before -k/-m filters or order plugins."""
    # Running with tryfirst=True ensures a test keeps the exact same assigned browser even when
    # filtered via -k/-m, retried with --reruns, or dispatched across parallel xdist workers.
    mode = normalize_browser_mode(config.getoption("--browser-mode"))
    assign_browsers_for_items(items=items, mode=mode, tests_dir=PROJECT_ROOT / "tests")


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Compile Allure HTML report automatically once all parallel workers finish."""
    # Runs once on master after all xdist workers flush their *-result.json files to reports/allure-results/.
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
    # Used by `urls` below to pick UAT vs PROD base domains from config/urls.py.
    return str(request.config.getoption("--env")).strip().upper()


@pytest.fixture(scope="session")
def urls(target_env: str) -> AppURLs:
    """Provide centralized URL configuration for the active environment."""
    # Used directly by tests/DDjason_auth.py and by `lumpsum_config_page` to open login/scheme URLs.
    return resolve_urls(env=target_env)


@pytest.fixture(scope="session")
def action_timeout_ms(request: pytest.FixtureRequest) -> int:
    """Return Playwright action timeout in milliseconds."""
    # Applied per test inside `app_page` for Playwright locator/navigation timeouts.
    return int(request.config.getoption("--action-timeout"))


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: Dict) -> Dict:
    """Disable emulated fixed viewport for real maximized desktop dimensions (no screen recording)."""
    # Overrides pytest-playwright defaults; consumed automatically when `app_page` opens a new context.
    return {
        **browser_context_args,
        "no_viewport": True,
        "ignore_https_errors": True,
    }


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: Dict, browser_name: str) -> Dict:
    """Ensure browser maximizes cleanly when headed and supports visual debugging flags."""
    # Overrides pytest-playwright browser launch options so `--headed` runs open maximized.
    existing_args = list(browser_type_launch_args.get("args", []))
    if browser_name == "chromium" and "--start-maximized" not in existing_args:
        existing_args.append("--start-maximized")
    return {
        **browser_type_launch_args,
        "args": existing_args,
    }


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    """Capture phase outcomes (PASS, FAIL, ERROR, TIMEOUT) cleanly on the test item."""
    # Stores setup/call/teardown results on `item` so `app_page` teardown can tell whether a failure
    # occurred during fixture setup (e.g. login timeout in `lumpsum_config_page`) or test assertion.
    outcome = yield
    rep = outcome.get_result()
    reports = getattr(item, "_outcome_reports", {})
    reports[rep.when] = (rep, call.excinfo)
    setattr(item, "_outcome_reports", reports)


def _classify_outcome(item: pytest.Item) -> tuple[str, str]:
    """Classify final outcome into PASS, FAIL, ERROR, or TIMEOUT with summary details."""
    # Called during `app_page` teardown to label logs, trace filenames, and failure screenshots.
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
    # Extracts `tc_id` from JSON-parametrized `case` so screenshots/traces/logs group by TC_ID.
    callspec = getattr(request.node, "callspec", None)
    if callspec and "case" in callspec.params and isinstance(callspec.params["case"], dict):
        tc_id = callspec.params["case"].get("tc_id")
        if tc_id:
            return str(tc_id)
    return request.node.name


@pytest.fixture(scope="session")
def browser_mode(request: pytest.FixtureRequest) -> str:
    """Return validated browser selection mode ('alternate', 'chrome', or 'edge')."""
    return normalize_browser_mode(request.config.getoption("--browser-mode"))


@pytest.fixture(scope="session")
def browser_pool(
    playwright: Playwright,
    browser_type_launch_args: Dict[str, Any],
    browser_name: str,
) -> Iterator[BrowserPool]:
    """Session-scoped BrowserPool that lazily launches and reuses Chrome/Edge instances."""
    # Why: Reusing 1 Chrome + 1 Edge Browser per worker process avoids launching a fresh browser
    # process for every test while still giving each test its own isolated BrowserContext/Page.
    pool = BrowserPool(
        playwright=playwright,
        base_launch_args=browser_type_launch_args,
        cli_browser_name=browser_name,
    )
    try:
        yield pool
    finally:
        pool.close_all()


@pytest.fixture
def assigned_browser(
    request: pytest.FixtureRequest,
    browser_mode: str,
    browser_name: str,
) -> str:
    """Resolve the deterministic target browser ('chrome' or 'edge') for the current test."""
    # Respect explicit non-Chromium --browser flags (firefox/webkit) from pytest-playwright.
    if (browser_name or "chromium").strip().lower() in ("firefox", "webkit"):
        return browser_name.strip().lower()
    assigned = getattr(request.node, "_assigned_browser", None)
    if assigned:
        return str(assigned)
    return "edge" if browser_mode == "edge" else "chrome"


@pytest.fixture
def app_page(
    browser_pool: BrowserPool,
    assigned_browser: str,
    browser_context_args: Dict,
    request: pytest.FixtureRequest,
    action_timeout_ms: int,
) -> Iterator[Page]:
    """Isolated per-test Playwright Page with tracing, API logging, screenshots, and Allure attachments."""
    # Why: Each test gets an isolated BrowserContext so cookies/auth tokens never leak between
    # alternating Chrome/Edge tests or parallel xdist workers. Used directly by tests/DDjason_auth.py,
    # and as the base fixture for `lumpsum_config_page` and `payment_page`.
    tc_id = _resolve_tc_id(request)
    browser_label = browser_display_name(assigned_browser)
    attempt = int(getattr(request.node, "execution_count", 1))
    worker_id = _worker_id(request.config)

    # Record assigned browser in Allure immediately so even setup failures carry browser metadata.
    allure.dynamic.parameter("browser", browser_label)
    allure.dynamic.label("browser", browser_label)

    media_ctx = MediaManager.start_context(
        mode="tests",
        run_id=tc_id,
        attempt=attempt,
        worker_id=worker_id,
    )

    context = None
    pw_page: Optional[Page] = None
    setup_error: Optional[BaseException] = None
    started = time.perf_counter()

    try:
        active_browser: Browser = browser_pool.get_browser(assigned_browser)
        context = active_browser.new_context(**browser_context_args)
        TraceManager.start(context)
        pw_page = context.new_page()
        pw_page.set_default_timeout(action_timeout_ms)
        pw_page.set_default_navigation_timeout(max(action_timeout_ms, 30000))
        attach_api_logger(pw_page, tc_id=tc_id, worker_id=worker_id)

        log_step(
            f"Starting test attempt={attempt} | browser={browser_label}",
            status="INFO",
            tc_id=tc_id,
            worker_id=worker_id,
            component="PytestFixture",
        )
        yield pw_page
    except BaseException as exc:
        setup_error = exc
        raise
    finally:
        duration_s = time.perf_counter() - started
        outcome, details = _classify_outcome(request.node)
        if setup_error is not None and outcome == "PASS":
            outcome = "ERROR"
            details = str(setup_error)

        if outcome != "PASS" and pw_page is not None and not pw_page.is_closed():
            MediaManager.capture_screenshot(
                pw_page,
                page_name="Failure",
                step_name=f"FINAL_{outcome}",
                is_final=True,
            )

        trace_path: Optional[Path] = None
        if context is not None:
            trace_path = TraceManager.stop_and_save(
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
                    f"browser={browser_label}",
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

        if pw_page is not None:
            try:
                pw_page.close()
            except Exception:
                pass
        if context is not None:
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
            browser=browser_label,
        )
        MediaManager.clear_context()


@pytest.fixture
def lumpsum_config_page(app_page: Page, urls: AppURLs, case: Dict[str, Any]) -> LumpsumConfigPage:
    """Authenticate, navigate via Dashboard -> Transact -> Lumpsum, and ready DIY config page."""
    # Why: The DIY Lumpsum config route requires an authenticated session and dashboard entry flow;
    # centralizing it here avoids duplicating Login + Dashboard steps across test modules and
    # inherits `app_page` tracing/screenshot capture if login fails.
    # Where used: tests/DDjason_lumpsum_config.py, tests/DDjason_jounrey.py, and `payment_page` below.
    inputs = case["inputs"]
    login_page = LoginPage(app_page)
    dashboard_page = DashboardPage(app_page)
    lumpsum_page = LumpsumConfigPage(app_page)

    login_page.open(urls.login_url)
    login_page.login(str(inputs["pan"]), str(inputs["otp"]))

    dashboard_page.initiate_lumpsum_journey()

    # Fallback to default scheme (AEF / 51Z) if a case omits scheme overrides.
    scheme_slug = str(inputs.get("scheme_slug", "AEF"))
    scheme_code = str(inputs.get("scheme_code", "51Z"))
    lumpsum_page.ensure_on_scheme_page(urls.lumpsum_config_url(scheme_slug, scheme_code), scheme_code)
    lumpsum_page.select_lumpsum_tab()
    return lumpsum_page


@pytest.fixture
def payment_page(lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any]) -> PaymentPage:
    """Complete Lumpsum Config + confirmation OTP to arrive on the /payment preview page."""
    # Why: /payment cannot be opened directly—it requires a completed Login + Lumpsum Config +
    # 4-digit confirmation OTP flow first. Chaining onto `lumpsum_config_page` runs that setup
    # automatically and hands tests a verified `PaymentPage` already on /payment.
    # Where used: tests/DDjason_payment.py (positive, negative, and boundary suites).
    inputs = case["inputs"]
    lumpsum_config_page.configure_and_submit(
        amount=str(inputs["amount"]),
        folio_number=str(inputs.get("folio_number", "")),
        # Reuse login OTP when a separate `confirm_otp` is not specified in the JSON case.
        otp=str(inputs.get("confirm_otp") or inputs["otp"]),
    )

    page_obj = PaymentPage(lumpsum_config_page.page)
    page_obj.expect_on_payment_page()
    return page_obj
