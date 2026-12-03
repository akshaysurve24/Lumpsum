"""Standalone visual headed slow-motion E2E Lumpsum debugging script.

Loads extracted test data directly from config/.env (without utils/env_config.py or
utils/script_runner.py) and enriches run metadata via utils/data_generator.py.
"""

import argparse
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional
from dotenv import dotenv_values
from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.urls import resolve_urls
from pages.dashboard_page import DashboardPage
from pages.login_page import LoginPage
from pages.lumpsum_config_page import LumpsumConfigPage
from pages.payment_page import PaymentPage
from pages.simulator_page import SimulatorPage
from pages.success_page import SuccessPage
from utils.allure_helper import (
    clean_allure_results,
    generate_allure_report,
    write_script_allure_result,
)
from utils.data_generator import generate_investor_metadata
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
from utils.transaction_store import record_success_transaction

SCRIPT_NAME = "debug_lumpsum_journey"
DEFAULT_ENV_PATH = PROJECT_ROOT / "config" / ".env"


def _as_bool(value: Optional[str], default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _as_int(value: Optional[str], default: int) -> int:
    try:
        return int(str(value).strip()) if value is not None and str(value).strip() else default
    except ValueError:
        return default


def _load_env_data(env_path: Path = DEFAULT_ENV_PATH) -> Dict[str, Any]:
    """Load extracted test data and browser visual settings directly from config/.env."""
    if not env_path.exists():
        raise FileNotFoundError(
            f"Missing environment file: {env_path}. Copy config/.env.example to config/.env first."
        )

    raw = dotenv_values(env_path)
    active_env = (raw.get("ENV") or "UAT").strip().upper()
    base_url = raw.get("PROD_BASE_URL") if active_env == "PROD" else raw.get("UAT_BASE_URL")

    return {
        "env": active_env,
        "base_url": base_url.strip() if base_url else None,
        "simulator_url": (raw.get("BILLDESK_SIMULATOR_URL") or "").strip() or None,
        "pan": (raw.get("LUMPSUM_PAN") or "").strip(),
        "otp": (raw.get("LUMPSUM_OTP") or "").strip(),
        "scheme_name": (raw.get("LUMPSUM_SCHEME_NAME") or "Aditya Birla Sun Life Flexi Cap Fund").strip(),
        "scheme_code": (raw.get("LUMPSUM_SCHEME_CODE") or "51Z").strip(),
        "scheme_slug": (raw.get("LUMPSUM_SCHEME_SLUG") or "AEF").strip(),
        "amount": (raw.get("LUMPSUM_AMOUNT") or "8500").strip(),
        "folio_number": (raw.get("LUMPSUM_FOLIO_NUMBER") or "").strip(),
        "payment_mode": (raw.get("LUMPSUM_PAYMENT_MODE") or "Netbanking").strip(),
        "bank_name": (raw.get("LUMPSUM_BANK_NAME") or "HDFC Bank Ltd").strip(),
        "simulator_status": (raw.get("LUMPSUM_SIMULATOR_STATUS") or "Success").strip(),
        "enable_payment_submission": _as_bool(raw.get("LUMPSUM_ENABLE_PAYMENT_SUBMISSION"), True),
        "headless": _as_bool(raw.get("HEADLESS"), False),
        "slow_mo": _as_int(raw.get("SLOW_MO"), 500),
        "timeout_ms": _as_int(raw.get("TIMEOUT"), 30000),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Visual headed slow-mo Lumpsum E2E script")
    parser.add_argument("--env", default=None, choices=["UAT", "PROD"], help="Optional environment override")
    parser.add_argument(
        "--headless",
        action="store_true",
        default=None,
        help="Run headless (defaults to config/.env HEADLESS=false)",
    )
    args = parser.parse_args()

    env_data = _load_env_data()
    headless = True if args.headless else env_data["headless"]
    target_env = args.env or env_data["env"]
    urls = resolve_urls(
        env=target_env,
        base_url_override=env_data["base_url"] if not args.env else None,
        simulator_url_override=env_data["simulator_url"],
    )

    archive_old_logs()
    init_run_logging(run_prefix=f"execution_{SCRIPT_NAME}")
    clean_allure_results()

    start_perf = time.perf_counter()
    start_epoch_ms = int(time.time() * 1000)
    media_ctx = MediaManager.start_context(
        mode="scripts",
        run_id=SCRIPT_NAME,
        attempt=1,
        worker_id="script",
    )

    meta = generate_investor_metadata()
    extra_params: Dict[str, str] = {
        "run_tag": meta["run_tag"],
        "scheme": f"{env_data['scheme_name']} ({env_data['scheme_code']}/{env_data['scheme_slug']})",
        "folio": env_data["folio_number"],
        "amount": env_data["amount"],
        "bank": env_data["bank_name"],
    }
    steps: List[Dict[str, Any]] = []

    def record_step(name: str, status: str = "PASS") -> None:
        now_ms = int(time.time() * 1000)
        steps.append({"name": name, "status": status, "start": now_ms, "stop": now_ms})
        log_step(name, status=status, tc_id=SCRIPT_NAME, worker_id="script", component=SCRIPT_NAME)

    pw: Optional[Playwright] = None
    browser: Optional[Browser] = None
    context: Optional[BrowserContext] = None
    page: Optional[Page] = None
    outcome = "PASS"
    error_msg = ""
    error_trace = ""

    try:
        pw = sync_playwright().start()
        browser = pw.chromium.launch(
            headless=headless,
            slow_mo=env_data["slow_mo"],
            args=["--start-maximized"],
        )
        # Screen recording intentionally omitted per project specification.
        context = browser.new_context(no_viewport=True, ignore_https_errors=True)
        TraceManager.start(context)
        page = context.new_page()
        page.set_default_timeout(env_data["timeout_ms"])
        attach_api_logger(page, tc_id=SCRIPT_NAME, worker_id="script")

        log_step(
            f"Started visual script ({urls.env}) | headless={headless} | slow_mo={env_data['slow_mo']}ms",
            status="INFO",
            tc_id=SCRIPT_NAME,
            worker_id="script",
            component=SCRIPT_NAME,
        )

        login_page = LoginPage(page)
        dashboard_page = DashboardPage(page)
        lumpsum_page = LumpsumConfigPage(page)
        payment_page = PaymentPage(page)
        simulator_page = SimulatorPage(page)
        success_page = SuccessPage(page)

        login_page.open(urls.login_url)
        login_page.login(env_data["pan"], env_data["otp"])
        record_step("Login with PAN & OTP from config/.env")

        dashboard_page.initiate_lumpsum_journey()
        record_step("Dismissed nominee popup and navigated via Transact -> Lumpsum")

        scheme_url = urls.lumpsum_config_url(env_data["scheme_slug"], env_data["scheme_code"])
        lumpsum_page.ensure_on_scheme_page(scheme_url, env_data["scheme_code"])
        lumpsum_page.configure_and_submit(
            amount=env_data["amount"],
            folio_number=env_data["folio_number"],
            otp=env_data["otp"],
        )
        record_step(
            f"Configured Lumpsum INR {env_data['amount']} on folio {env_data['folio_number']} and confirmed OTP"
        )

        payment_page.complete_payment_preview(
            bank_name=env_data["bank_name"],
            submit_payment=env_data["enable_payment_submission"],
        )
        record_step(f"Completed payment preview ({env_data['payment_mode']} - {env_data['bank_name']})")

        if env_data["enable_payment_submission"]:
            simulator_page.handle_simulator(status=env_data["simulator_status"])
            record_step(f"Submitted BillDesk simulator status={env_data['simulator_status']}")

            success_page.verify_success_page()
            txn = record_success_transaction(
                success_page,
                folio_number=env_data["folio_number"],
                source=SCRIPT_NAME,
                env=urls.env,
            )
            extra_params["transaction_no"] = txn
            record_step(f"Extracted and saved transaction '{txn}' for folio {env_data['folio_number']}")
            success_page.click_track_status()
            success_page.close_track_status()
            success_page.click_back_to_home()
            record_step("Verified order success screen, Track Status open/close, and Back to Home")

    except (PlaywrightTimeoutError, TimeoutError) as exc:
        outcome = "TIMEOUT"
        error_msg = str(exc)
        error_trace = traceback.format_exc()
        raise
    except AssertionError as exc:
        outcome = "FAIL"
        error_msg = str(exc)
        error_trace = traceback.format_exc()
        raise
    except Exception as exc:
        outcome = "ERROR"
        error_msg = str(exc)
        error_trace = traceback.format_exc()
        raise
    finally:
        stop_epoch_ms = int(time.time() * 1000)
        duration_s = time.perf_counter() - start_perf

        if outcome != "PASS" and page is not None and not page.is_closed():
            MediaManager.capture_screenshot(
                page,
                page_name="Failure",
                step_name=f"FINAL_{outcome}",
                is_final=True,
            )

        trace_path: Optional[Path] = None
        if context is not None:
            trace_path = TraceManager.stop_and_save(
                context,
                mode="scripts",
                run_id=SCRIPT_NAME,
                outcome=outcome,
                attempt=1,
                worker_id="script",
            )
            try:
                context.close()
            except Exception:
                pass

        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass

        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass

        log_outcome(
            tc_id=SCRIPT_NAME,
            outcome=outcome,
            attempt=1,
            duration_s=duration_s,
            worker_id="script",
            details=error_msg,
        )

        shots = media_ctx.captured_files if media_ctx else []
        params = {
            "env": urls.env,
            "headless": str(headless),
            "slow_mo_ms": str(env_data["slow_mo"]),
            **extra_params,
        }
        write_script_allure_result(
            script_name=SCRIPT_NAME,
            outcome=outcome,
            start_epoch_ms=start_epoch_ms,
            stop_epoch_ms=stop_epoch_ms,
            steps=steps,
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
            tc_id=SCRIPT_NAME,
            worker_id="script",
            component=SCRIPT_NAME,
        )
        MediaManager.clear_context()


if __name__ == "__main__":
    main()
