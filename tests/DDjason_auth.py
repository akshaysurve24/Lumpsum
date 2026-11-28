"""JSON-driven parallel Authentication test suite (strictly static JSON data)."""

from typing import Any, Callable, Dict
import allure
import pytest
from playwright.sync_api import Page, expect

from config.urls import AppURLs
from pages.login_page import LoginPage
from utils.json_reader import build_pytest_params


def _run_valid_login(login_page: LoginPage, inputs: Dict[str, Any], expected: Dict[str, Any]) -> None:
    login_page.login(inputs["pan"], inputs["otp"])
    assert expected["url_not_contains"] not in login_page.page.url.lower()


def _run_continue_disabled(login_page: LoginPage, inputs: Dict[str, Any], _expected: Dict[str, Any]) -> None:
    if inputs.get("pan"):
        login_page.enter_pan(inputs["pan"], preserve_case=True)
    login_page.set_terms(bool(inputs.get("accept_terms", True)))
    login_page.expect_continue_disabled()


def _run_special_chars(login_page: LoginPage, inputs: Dict[str, Any], _expected: Dict[str, Any]) -> None:
    login_page.enter_pan(inputs["pan"], preserve_case=True)
    login_page.set_terms(bool(inputs.get("accept_terms", True)))
    current_val = login_page.get_pan_value()
    forbidden = str(inputs.get("forbidden_char", "$"))
    assert forbidden not in current_val or login_page.continue_button.is_disabled(), (
        f"Forbidden char '{forbidden}' accepted with enabled button (value='{current_val}')"
    )


def _run_otp_challenge_blocked(login_page: LoginPage, inputs: Dict[str, Any], _expected: Dict[str, Any]) -> None:
    login_page.enter_pan(inputs["pan"])
    login_page.set_terms(bool(inputs.get("accept_terms", True)))
    login_page.click_continue(wait_until_enabled=True)
    login_page.enter_otp(inputs["otp"], expect_redirect=False)
    login_page.expect_still_on_login()


def _run_lowercase_pan(login_page: LoginPage, inputs: Dict[str, Any], expected: Dict[str, Any]) -> None:
    login_page.enter_pan(inputs["pan"], preserve_case=True)
    login_page.set_terms(bool(inputs.get("accept_terms", True)))
    val = login_page.get_pan_value()
    assert val.upper() == expected["normalized_pan"], f"Expected {expected['normalized_pan']}, got '{val}'"
    if expected.get("continue_enabled"):
        login_page.expect_continue_enabled()


def _run_pan_length_boundary(login_page: LoginPage, inputs: Dict[str, Any], expected: Dict[str, Any]) -> None:
    login_page.enter_pan(inputs["pan"], preserve_case=True)
    login_page.set_terms(bool(inputs.get("accept_terms", True)))
    val = login_page.get_pan_value()
    target_len = int(expected.get("max_length") or expected.get("expected_length") or 10)
    assert len(val) == target_len, f"Expected PAN length {target_len}, got {len(val)} ('{val}')"
    if expected.get("continue_enabled"):
        login_page.expect_continue_enabled()


AUTH_HANDLERS: Dict[str, Callable[[LoginPage, Dict[str, Any], Dict[str, Any]], None]] = {
    "valid_login": _run_valid_login,
    "short_pan": _run_continue_disabled,
    "empty_pan": _run_continue_disabled,
    "missing_terms": _run_continue_disabled,
    "special_chars_pan": _run_special_chars,
    "incomplete_otp": _run_otp_challenge_blocked,
    "invalid_otp": _run_otp_challenge_blocked,
    "lowercase_pan": _run_lowercase_pan,
    "pan_max_length_truncation": _run_pan_length_boundary,
    "exact_pan_length": _run_pan_length_boundary,
}


@pytest.mark.parametrize("case", build_pytest_params("auth_cases.json"))
def test_auth_json_cases(app_page: Page, urls: AppURLs, case: Dict[str, Any]) -> None:
    """Execute static JSON-driven positive, negative, and boundary authentication cases."""
    allure.dynamic.title(f"{case['tc_id']}: {case['test_name']}")
    allure.dynamic.parameter("category", case["category"])
    allure.dynamic.parameter("action", case["action"])

    login_page = LoginPage(app_page)
    login_page.open(urls.login_url)

    handler = AUTH_HANDLERS.get(case["action"])
    if handler is None:
        raise ValueError(f"Unsupported auth test action: {case['action']}")

    handler(login_page, case["inputs"], case["expected"])
    expect(app_page).to_have_url(app_page.url)
