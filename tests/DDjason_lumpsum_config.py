"""JSON-driven Lumpsum Config (DIY) page test suite with Login -> Dashboard fixture prerequisite."""

from typing import Any, Callable, Dict
import allure
import pytest

from pages.lumpsum_config_page import LumpsumConfigPage
from pages.payment_page import PaymentPage
from utils.json_reader import build_pytest_params


def _apply_inputs(lumpsum_config_page: LumpsumConfigPage, inputs: Dict[str, Any]) -> None:
    lumpsum_config_page.apply_inputs(
        amount=str(inputs.get("amount", "")),
        folio_number=str(inputs.get("folio_number", "")),
        accept_terms=bool(inputs.get("accept_terms", True)),
    )


def _run_config_ready(
    lumpsum_config_page: LumpsumConfigPage, inputs: Dict[str, Any], _expected: Dict[str, Any]
) -> None:
    _apply_inputs(lumpsum_config_page, inputs)
    lumpsum_config_page.expect_lumpsum_tab_selected()
    lumpsum_config_page.expect_folio_displayed(str(inputs.get("folio_number", "")))
    lumpsum_config_page.expect_start_investing_enabled()


def _run_config_submit_to_payment(
    lumpsum_config_page: LumpsumConfigPage, inputs: Dict[str, Any], _expected: Dict[str, Any]
) -> None:
    lumpsum_config_page.configure_and_submit(
        amount=str(inputs["amount"]),
        folio_number=str(inputs.get("folio_number", "")),
        otp=str(inputs.get("confirm_otp") or inputs["otp"]),
    )
    PaymentPage(lumpsum_config_page.page).expect_on_payment_page()


def _run_amount_rejected(
    lumpsum_config_page: LumpsumConfigPage, inputs: Dict[str, Any], _expected: Dict[str, Any]
) -> None:
    _apply_inputs(lumpsum_config_page, inputs)
    lumpsum_config_page.expect_start_investing_disabled_or_warning()


def _run_start_investing_disabled(
    lumpsum_config_page: LumpsumConfigPage, inputs: Dict[str, Any], _expected: Dict[str, Any]
) -> None:
    _apply_inputs(lumpsum_config_page, inputs)
    lumpsum_config_page.expect_start_investing_disabled()


def _run_amount_sanitized_or_rejected(
    lumpsum_config_page: LumpsumConfigPage, inputs: Dict[str, Any], _expected: Dict[str, Any]
) -> None:
    _apply_inputs(lumpsum_config_page, inputs)
    lumpsum_config_page.expect_amount_sanitized_or_rejected(str(inputs.get("forbidden_chars", "")))


def _run_confirm_otp_blocked(
    lumpsum_config_page: LumpsumConfigPage, inputs: Dict[str, Any], _expected: Dict[str, Any]
) -> None:
    _apply_inputs(lumpsum_config_page, inputs)
    lumpsum_config_page.click_start_investing(wait_until_enabled=True)
    lumpsum_config_page.enter_confirmation_otp(str(inputs["confirm_otp"]), expect_payment_redirect=False)
    lumpsum_config_page.expect_not_on_payment_page()


def _run_amount_boundary_enabled(
    lumpsum_config_page: LumpsumConfigPage, inputs: Dict[str, Any], _expected: Dict[str, Any]
) -> None:
    _apply_inputs(lumpsum_config_page, inputs)
    lumpsum_config_page.expect_start_investing_enabled()


LUMPSUM_CONFIG_HANDLERS: Dict[str, Callable[[LumpsumConfigPage, Dict[str, Any], Dict[str, Any]], None]] = {
    "valid_config_ready": _run_config_ready,
    "folio_switch_ready": _run_config_ready,
    "valid_config_submit_to_payment": _run_config_submit_to_payment,
    "zero_amount": _run_amount_rejected,
    "empty_amount": _run_start_investing_disabled,
    "non_numeric_amount": _run_amount_sanitized_or_rejected,
    "negative_sign_amount": _run_amount_sanitized_or_rejected,
    "below_min_amount": _run_amount_rejected,
    "missing_terms": _run_start_investing_disabled,
    "incomplete_confirm_otp": _run_confirm_otp_blocked,
    "invalid_confirm_otp": _run_confirm_otp_blocked,
    "exact_min_amount": _run_amount_boundary_enabled,
    "above_min_amount": _run_amount_boundary_enabled,
    "leading_zero_amount": _run_amount_boundary_enabled,
    "high_investment_boundary": _run_amount_boundary_enabled,
}


def _execute_lumpsum_config_case(lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any]) -> None:
    allure.dynamic.title(f"{case['tc_id']}: {case['test_name']}")
    allure.dynamic.parameter("category", case["category"])
    allure.dynamic.parameter("action", case["action"])
    if case["inputs"].get("folio_number"):
        allure.dynamic.parameter("folio_number", case["inputs"]["folio_number"])
    if case["inputs"].get("amount") is not None:
        allure.dynamic.parameter("amount", case["inputs"]["amount"])

    handler = LUMPSUM_CONFIG_HANDLERS.get(case["action"])
    if handler is None:
        raise ValueError(f"Unsupported Lumpsum Config test action: {case['action']}")

    handler(lumpsum_config_page, case["inputs"], case["expected"])


@pytest.mark.parametrize("case", build_pytest_params("lumpsum_config_cases.json", category="positive"))
def test_lumpsum_config_positive(lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any]) -> None:
    """Execute static JSON positive tests for Lumpsum Config (DIY) page."""
    _execute_lumpsum_config_case(lumpsum_config_page, case)


@pytest.mark.parametrize("case", build_pytest_params("lumpsum_config_cases.json", category="negative"))
def test_lumpsum_config_negative(lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any]) -> None:
    """Execute static JSON negative tests for Lumpsum Config (DIY) page."""
    _execute_lumpsum_config_case(lumpsum_config_page, case)


@pytest.mark.parametrize("case", build_pytest_params("lumpsum_config_cases.json", category="boundary"))
def test_lumpsum_config_boundary(lumpsum_config_page: LumpsumConfigPage, case: Dict[str, Any]) -> None:
    """Execute static JSON boundary tests for Lumpsum Config (DIY) page."""
    _execute_lumpsum_config_case(lumpsum_config_page, case)
