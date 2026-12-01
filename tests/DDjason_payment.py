"""JSON-driven Payment page test suite with Login -> Lumpsum Config fixture prerequisite."""

from typing import Any, Callable, Dict
import allure
import pytest

from config.urls import AppURLs
from pages.payment_page import PaymentPage
from pages.simulator_page import SimulatorPage
from pages.success_page import SuccessPage
from utils.json_reader import build_pytest_params
from utils.transaction_store import record_success_transaction


def _run_payment_preview_ready(payment_page: PaymentPage, case: Dict[str, Any], _urls: AppURLs) -> None:
    inputs = case["inputs"]
    bank_name = str(inputs.get("bank_name", "HDFC Bank Ltd"))
    payment_page.complete_payment_preview(bank_name=bank_name, submit_payment=False)
    payment_page.expect_bank_selected(bank_name)
    payment_page.expect_proceed_enabled()
    payment_page.expect_still_on_payment_page()


def _run_proceed_to_simulator(payment_page: PaymentPage, case: Dict[str, Any], _urls: AppURLs) -> None:
    inputs = case["inputs"]
    payment_page.complete_payment_preview(
        bank_name=str(inputs.get("bank_name", "HDFC Bank Ltd")),
        submit_payment=True,
    )
    SimulatorPage(payment_page.page).wait_for_simulator_page()


def _run_payment_simulator_success(payment_page: PaymentPage, case: Dict[str, Any], urls: AppURLs) -> None:
    inputs = case["inputs"]
    expected = case["expected"]
    payment_page.complete_payment_preview(
        bank_name=str(inputs.get("bank_name", "HDFC Bank Ltd")),
        submit_payment=True,
    )
    SimulatorPage(payment_page.page).handle_simulator(status=str(inputs.get("simulator_status", "Success")))

    success_page = SuccessPage(payment_page.page)
    success_page.verify_success_page()
    txn = record_success_transaction(
        success_page,
        folio_number=str(inputs.get("folio_number", "")),
        source=str(case["tc_id"]),
        env=urls.env,
    )
    allure.dynamic.parameter("transaction_no", txn)

    expected_not = str(expected.get("url_not_contains", "/login")).lower()
    assert expected_not not in payment_page.page.url.lower()


def _run_unavailable_bank_rejected(payment_page: PaymentPage, case: Dict[str, Any], _urls: AppURLs) -> None:
    payment_page.select_netbanking()
    payment_page.expect_bank_not_available(str(case["inputs"].get("bank_name", "")))


def _run_payment_simulator_failure(payment_page: PaymentPage, case: Dict[str, Any], _urls: AppURLs) -> None:
    inputs = case["inputs"]
    expected = case["expected"]
    payment_page.complete_payment_preview(
        bank_name=str(inputs.get("bank_name", "HDFC Bank Ltd")),
        submit_payment=True,
    )
    SimulatorPage(payment_page.page).handle_simulator(status=str(inputs.get("simulator_status", "Failure")))

    expected_not = str(expected.get("url_not_contains", "/success")).lower()
    assert expected_not not in payment_page.page.url.lower(), (
        f"Payment simulator failure should not redirect to '{expected_not}', got '{payment_page.page.url}'"
    )


PAYMENT_HANDLERS: Dict[str, Callable[[PaymentPage, Dict[str, Any], AppURLs], None]] = {
    "payment_preview_ready": _run_payment_preview_ready,
    "proceed_to_simulator": _run_proceed_to_simulator,
    "payment_simulator_success": _run_payment_simulator_success,
    "unavailable_bank_selection": _run_unavailable_bank_rejected,
    "empty_bank_name": _run_unavailable_bank_rejected,
    "special_char_bank_name": _run_unavailable_bank_rejected,
    "payment_simulator_failure": _run_payment_simulator_failure,
    "min_amount_payment_preview": _run_payment_preview_ready,
    "high_amount_payment_preview": _run_payment_preview_ready,
    "case_insensitive_bank_match": _run_payment_preview_ready,
    "whitespace_padded_bank_match": _run_payment_preview_ready,
}


def _execute_payment_case(payment_page: PaymentPage, urls: AppURLs, case: Dict[str, Any]) -> None:
    allure.dynamic.title(f"{case['tc_id']}: {case['test_name']}")
    allure.dynamic.parameter("category", case["category"])
    allure.dynamic.parameter("action", case["action"])
    if case["inputs"].get("folio_number"):
        allure.dynamic.parameter("folio_number", case["inputs"]["folio_number"])
    if case["inputs"].get("amount") is not None:
        allure.dynamic.parameter("amount", case["inputs"]["amount"])
    if case["inputs"].get("bank_name") is not None:
        allure.dynamic.parameter("bank_name", case["inputs"]["bank_name"])

    handler = PAYMENT_HANDLERS.get(case["action"])
    if handler is None:
        raise ValueError(f"Unsupported Payment test action: {case['action']}")

    handler(payment_page, case, urls)


@pytest.mark.parametrize("case", build_pytest_params("payment_cases.json", category="positive"))
def test_payment_positive(payment_page: PaymentPage, urls: AppURLs, case: Dict[str, Any]) -> None:
    """Execute static JSON positive tests for Payment page."""
    _execute_payment_case(payment_page, urls, case)


@pytest.mark.parametrize("case", build_pytest_params("payment_cases.json", category="negative"))
def test_payment_negative(payment_page: PaymentPage, urls: AppURLs, case: Dict[str, Any]) -> None:
    """Execute static JSON negative tests for Payment page."""
    _execute_payment_case(payment_page, urls, case)


@pytest.mark.parametrize("case", build_pytest_params("payment_cases.json", category="boundary"))
def test_payment_boundary(payment_page: PaymentPage, urls: AppURLs, case: Dict[str, Any]) -> None:
    """Execute static JSON boundary tests for Payment page."""
    _execute_payment_case(payment_page, urls, case)
