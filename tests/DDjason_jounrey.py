"""JSON-driven parallel Lumpsum Journey test suite (strictly static JSON data)."""

from typing import Any, Callable, Dict
import allure
import pytest
from playwright.sync_api import Page

from config.urls import AppURLs
from pages.dashboard_page import DashboardPage
from pages.login_page import LoginPage
from pages.lumpsum_config_page import LumpsumConfigPage
from pages.payment_page import PaymentPage
from pages.simulator_page import SimulatorPage
from pages.success_page import SuccessPage
from utils.json_reader import build_pytest_params


def _navigate_to_lumpsum_config(page: Page, urls: AppURLs, inputs: Dict[str, Any]) -> LumpsumConfigPage:
    """Shared login -> dashboard -> Lumpsum config navigation flow without duplicated code."""
    login_page = LoginPage(page)
    dashboard_page = DashboardPage(page)
    lumpsum_page = LumpsumConfigPage(page)

    login_page.open(urls.login_url)
    login_page.login(inputs["pan"], inputs["otp"])

    dashboard_page.initiate_lumpsum_journey()

    scheme_slug = inputs.get("scheme_slug", "AEF")
    scheme_code = inputs.get("scheme_code", "51Z")
    lumpsum_page.ensure_on_scheme_page(urls.lumpsum_config_url(scheme_slug, scheme_code), scheme_code)
    lumpsum_page.select_lumpsum_tab()
    return lumpsum_page


def _run_e2e_lumpsum_success(page: Page, urls: AppURLs, inputs: Dict[str, Any], expected: Dict[str, Any]) -> None:
    lumpsum_page = _navigate_to_lumpsum_config(page, urls, inputs)
    lumpsum_page.configure_and_submit(
        amount=str(inputs["amount"]),
        folio_number=str(inputs["folio_number"]),
        otp=str(inputs.get("confirm_otp") or inputs["otp"]),
    )

    payment_page = PaymentPage(page)
    payment_page.complete_payment_preview(
        bank_name=inputs.get("bank_name", "HDFC Bank Ltd"),
        submit_payment=bool(inputs.get("submit_payment", True)),
    )

    simulator_page = SimulatorPage(page)
    simulator_page.handle_simulator(status=inputs.get("simulator_status", "Success"))

    success_page = SuccessPage(page)
    success_page.verify_success_page()
    success_page.click_track_status()
    success_page.click_back_to_home()

    expected_url_part = str(expected.get("url_not_contains", "/login"))
    assert expected_url_part not in page.url.lower()


def _run_e2e_simulator_failure(page: Page, urls: AppURLs, inputs: Dict[str, Any], expected: Dict[str, Any]) -> None:
    lumpsum_page = _navigate_to_lumpsum_config(page, urls, inputs)
    lumpsum_page.configure_and_submit(
        amount=str(inputs["amount"]),
        folio_number=str(inputs["folio_number"]),
        otp=str(inputs.get("confirm_otp") or inputs["otp"]),
    )

    payment_page = PaymentPage(page)
    payment_page.complete_payment_preview(
        bank_name=inputs.get("bank_name", "HDFC Bank Ltd"),
        submit_payment=True,
    )

    simulator_page = SimulatorPage(page)
    simulator_page.handle_simulator(status=inputs.get("simulator_status", "Failure"))

    expected_not = str(expected.get("url_not_contains", "/success")).lower()
    assert expected_not not in page.url.lower(), (
        f"Simulator failure should not redirect to '{expected_not}', got '{page.url}'"
    )


def _run_amount_rejected(page: Page, urls: AppURLs, inputs: Dict[str, Any], _expected: Dict[str, Any]) -> None:
    lumpsum_page = _navigate_to_lumpsum_config(page, urls, inputs)
    lumpsum_page.enter_investment_amount(str(inputs["amount"]))
    lumpsum_page.select_folio(str(inputs.get("folio_number", "")))
    lumpsum_page.set_terms(bool(inputs.get("accept_terms", True)))
    lumpsum_page.expect_start_investing_disabled_or_warning()


def _run_missing_terms(page: Page, urls: AppURLs, inputs: Dict[str, Any], _expected: Dict[str, Any]) -> None:
    lumpsum_page = _navigate_to_lumpsum_config(page, urls, inputs)
    lumpsum_page.enter_investment_amount(str(inputs["amount"]))
    lumpsum_page.select_folio(str(inputs.get("folio_number", "")))
    lumpsum_page.set_terms(False)
    lumpsum_page.expect_start_investing_disabled()


def _run_invalid_confirm_otp(page: Page, urls: AppURLs, inputs: Dict[str, Any], _expected: Dict[str, Any]) -> None:
    lumpsum_page = _navigate_to_lumpsum_config(page, urls, inputs)
    lumpsum_page.enter_investment_amount(str(inputs["amount"]))
    lumpsum_page.select_folio(str(inputs.get("folio_number", "")))
    lumpsum_page.set_terms(True)
    lumpsum_page.click_start_investing(wait_until_enabled=True)
    lumpsum_page.enter_confirmation_otp(str(inputs["confirm_otp"]), expect_payment_redirect=False)
    lumpsum_page.expect_not_on_payment_page()


def _run_amount_accepted_boundary(page: Page, urls: AppURLs, inputs: Dict[str, Any], _expected: Dict[str, Any]) -> None:
    lumpsum_page = _navigate_to_lumpsum_config(page, urls, inputs)
    lumpsum_page.enter_investment_amount(str(inputs["amount"]))
    lumpsum_page.select_folio(str(inputs.get("folio_number", "")))
    lumpsum_page.set_terms(bool(inputs.get("accept_terms", True)))
    lumpsum_page.expect_start_investing_enabled()


LUMPSUM_HANDLERS: Dict[str, Callable[[Page, AppURLs, Dict[str, Any], Dict[str, Any]], None]] = {
    "e2e_lumpsum_success": _run_e2e_lumpsum_success,
    "e2e_simulator_failure": _run_e2e_simulator_failure,
    "below_min_amount": _run_amount_rejected,
    "zero_amount": _run_amount_rejected,
    "missing_terms": _run_missing_terms,
    "invalid_confirm_otp": _run_invalid_confirm_otp,
    "exact_min_amount": _run_amount_accepted_boundary,
    "high_investment_boundary": _run_amount_accepted_boundary,
}


@pytest.mark.parametrize("case", build_pytest_params("lumpsum_cases.json"))
def test_lumpsum_journey_json_cases(app_page: Page, urls: AppURLs, case: Dict[str, Any]) -> None:
    """Execute static JSON-driven Lumpsum journey positive, negative, and boundary test cases."""
    allure.dynamic.title(f"{case['tc_id']}: {case['test_name']}")
    allure.dynamic.parameter("category", case["category"])
    allure.dynamic.parameter("action", case["action"])
    if case["inputs"].get("folio_number"):
        allure.dynamic.parameter("folio_number", case["inputs"]["folio_number"])
    if case["inputs"].get("amount") is not None:
        allure.dynamic.parameter("amount", case["inputs"]["amount"])

    handler = LUMPSUM_HANDLERS.get(case["action"])
    if handler is None:
        raise ValueError(f"Unsupported Lumpsum test action: {case['action']}")

    handler(app_page, urls, case["inputs"], case["expected"])
