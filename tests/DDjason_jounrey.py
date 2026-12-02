"""JSON-driven parallel Lumpsum Journey test suite (strictly static JSON data)."""

from typing import Any, Callable, Dict, Optional
import allure
import pytest

from config.urls import AppURLs
from pages.lumpsum_config_page import LumpsumConfigPage
from pages.payment_page import PaymentPage
from pages.simulator_page import SimulatorPage
from pages.success_page import SuccessPage
from utils.json_reader import build_pytest_params
from utils.transaction_store import record_success_transaction


def _apply_case_inputs(
    lumpsum_config_page: LumpsumConfigPage,
    inputs: Dict[str, Any],
    accept_terms: Optional[bool] = None,
) -> None:
    terms = bool(inputs.get("accept_terms", True)) if accept_terms is None else accept_terms
    lumpsum_config_page.apply_inputs(
        amount=str(inputs.get("amount", "")),
        folio_number=str(inputs.get("folio_number", "")),
        accept_terms=terms,
    )


def _submit_to_simulator(
    lumpsum_config_page: LumpsumConfigPage,
    inputs: Dict[str, Any],
    default_status: str,
) -> None:
    lumpsum_config_page.configure_and_submit(
        amount=str(inputs["amount"]),
        folio_number=str(inputs["folio_number"]),
        otp=str(inputs.get("confirm_otp") or inputs["otp"]),
    )
    payment_page = PaymentPage(lumpsum_config_page.page)
    payment_page.expect_on_payment_page()
    payment_page.complete_payment_preview(
        bank_name=inputs.get("bank_name", "HDFC Bank Ltd"),
        submit_payment=bool(inputs.get("submit_payment", True)),
    )
    SimulatorPage(lumpsum_config_page.page).handle_simulator(
        status=inputs.get("simulator_status", default_status),
    )


def _run_e2e_lumpsum_success(
    lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any], urls: AppURLs
) -> None:
    inputs = case["inputs"]
    expected = case["expected"]
    _submit_to_simulator(lumpsum_config_page, inputs, default_status="Success")

    success_page = SuccessPage(lumpsum_config_page.page)
    success_page.verify_success_page()
    txn = record_success_transaction(
        success_page,
        folio_number=str(inputs.get("folio_number", "")),
        source=str(case["tc_id"]),
        env=urls.env,
    )
    allure.dynamic.parameter("transaction_no", txn)
    success_page.click_track_status()
    success_page.close_track_status()
    success_page.click_back_to_home()

    expected_url_part = str(expected.get("url_not_contains", "/login"))
    assert expected_url_part not in lumpsum_config_page.page.url.lower()


def _run_e2e_simulator_failure(
    lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any], _urls: AppURLs
) -> None:
    inputs = case["inputs"]
    expected = case["expected"]
    _submit_to_simulator(lumpsum_config_page, inputs, default_status="Failure")

    expected_not = str(expected.get("url_not_contains", "/success")).lower()
    assert expected_not not in lumpsum_config_page.page.url.lower(), (
        f"Simulator failure should not redirect to '{expected_not}', got '{lumpsum_config_page.page.url}'"
    )


def _run_amount_rejected(
    lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any], _urls: AppURLs
) -> None:
    _apply_case_inputs(lumpsum_config_page, case["inputs"])
    lumpsum_config_page.expect_start_investing_disabled_or_warning()


def _run_missing_terms(
    lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any], _urls: AppURLs
) -> None:
    _apply_case_inputs(lumpsum_config_page, case["inputs"], accept_terms=False)
    lumpsum_config_page.expect_start_investing_disabled()


def _run_invalid_confirm_otp(
    lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any], _urls: AppURLs
) -> None:
    inputs = case["inputs"]
    _apply_case_inputs(lumpsum_config_page, inputs, accept_terms=True)
    lumpsum_config_page.click_start_investing(wait_until_enabled=True)
    lumpsum_config_page.enter_confirmation_otp(str(inputs["confirm_otp"]), expect_payment_redirect=False)
    lumpsum_config_page.expect_not_on_payment_page()


def _run_amount_accepted_boundary(
    lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any], _urls: AppURLs
) -> None:
    _apply_case_inputs(lumpsum_config_page, case["inputs"])
    lumpsum_config_page.expect_start_investing_enabled()


LUMPSUM_HANDLERS: Dict[str, Callable[[LumpsumConfigPage, Dict[str, Any], AppURLs], None]] = {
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
def test_lumpsum_journey_json_cases(
    lumpsum_config_page: LumpsumConfigPage, urls: AppURLs, case: Dict[str, Any]
) -> None:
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

    handler(lumpsum_config_page, case, urls)
