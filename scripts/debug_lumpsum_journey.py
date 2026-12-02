"""Standalone visual headed slow-motion E2E Lumpsum debugging script.

Strictly consumes extracted test data from config/.env (never used by tests/)
and enriches execution metadata via utils/data_generator.py.
"""

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pages.dashboard_page import DashboardPage
from pages.login_page import LoginPage
from pages.lumpsum_config_page import LumpsumConfigPage
from pages.payment_page import PaymentPage
from pages.simulator_page import SimulatorPage
from pages.success_page import SuccessPage
from utils.data_generator import generate_investor_metadata
from utils.script_runner import ScriptRunner
from utils.transaction_store import record_success_transaction


def main() -> None:
    parser = argparse.ArgumentParser(description="Visual headed slow-mo Lumpsum E2E script")
    parser.add_argument("--env", default=None, choices=["UAT", "PROD"], help="Optional environment override")
    parser.add_argument("--headless", action="store_true", default=None, help="Run headless (defaults to config/.env HEADLESS=false)")
    args = parser.parse_args()

    headless_override = True if args.headless else None
    with ScriptRunner(script_name="debug_lumpsum_journey", env_override=args.env, headless_override=headless_override) as runner:
        env = runner.env_data
        meta = generate_investor_metadata()
        runner.add_param("run_tag", meta["run_tag"])
        runner.add_param("scheme", f"{env.scheme_name} ({env.scheme_code}/{env.scheme_slug})")
        runner.add_param("folio", env.folio_number)
        runner.add_param("amount", env.amount)
        runner.add_param("bank", env.bank_name)

        page = runner.page
        assert page is not None

        login_page = LoginPage(page)
        dashboard_page = DashboardPage(page)
        lumpsum_page = LumpsumConfigPage(page)
        payment_page = PaymentPage(page)
        simulator_page = SimulatorPage(page)
        success_page = SuccessPage(page)

        login_page.open(runner.urls.login_url)
        login_page.login(env.pan, env.otp)
        runner.record_step("Login with PAN & OTP from config/.env")

        dashboard_page.initiate_lumpsum_journey()
        runner.record_step("Dismissed nominee popup and navigated via Transact -> Lumpsum")

        scheme_url = runner.urls.lumpsum_config_url(env.scheme_slug, env.scheme_code)
        lumpsum_page.ensure_on_scheme_page(scheme_url, env.scheme_code)
        lumpsum_page.configure_and_submit(
            amount=env.amount,
            folio_number=env.folio_number,
            otp=env.otp,
        )
        runner.record_step(f"Configured Lumpsum INR {env.amount} on folio {env.folio_number} and confirmed OTP")

        payment_page.complete_payment_preview(
            bank_name=env.bank_name,
            submit_payment=env.enable_payment_submission,
        )
        runner.record_step(f"Completed payment preview ({env.payment_mode} - {env.bank_name})")

        if env.enable_payment_submission:
            simulator_page.handle_simulator(status=env.simulator_status)
            runner.record_step(f"Submitted BillDesk simulator status={env.simulator_status}")

            success_page.verify_success_page()
            txn = record_success_transaction(
                success_page,
                folio_number=env.folio_number,
                source=runner.script_name,
                env=runner.urls.env,
            )
            runner.add_param("transaction_no", txn)
            runner.record_step(f"Extracted and saved transaction '{txn}' for folio {env.folio_number}")
            success_page.click_track_status()
            success_page.close_track_status()
            success_page.click_back_to_home()
            runner.record_step("Verified order success screen, Track Status open/close, and Back to Home")


if __name__ == "__main__":
    main()
