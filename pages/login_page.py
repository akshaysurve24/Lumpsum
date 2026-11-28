"""LoginPage POM encapsulating PAN authentication, consent, and 4-digit OTP verification."""

import re
from playwright.sync_api import Locator, Page, expect

from pages.base_page import BasePage


class LoginPage(BasePage):
    """Investor portal login page object using Playwright locators and web-first assertions."""

    def __init__(self, page: Page):
        super().__init__(page)
        self.pan_input: Locator = page.locator("#panNumber, input[formcontrolname='panNumber' i]").first
        self.terms_checkbox: Locator = page.locator("#agree, button#agree[role='checkbox']").first
        self.continue_button: Locator = page.get_by_role("button", name="Continue with PAN").first

    def otp_digit(self, index: int) -> Locator:
        """Locate 1-based OTP digit input using accessible role/name with aria-label fallback."""
        return (
            self.page.get_by_role("textbox", name=f"OTP digit {index}")
            .or_(self.page.locator(f"input[aria-label='OTP digit {index}']"))
            .first
        )

    def open(self, login_url: str) -> None:
        """Navigate to the login page and verify PAN field readiness."""
        self.navigate(login_url, step_name="login_page")
        expect(self.pan_input).to_be_attached(timeout=20000)

    def enter_pan(self, pan: str, preserve_case: bool = False) -> None:
        """Type PAN sequentially so reactive Angular validation and auto-uppercase fire."""
        text = pan if preserve_case else pan.upper()
        self.fill(self.pan_input, text, step_name="enter_pan", sequential=True, delay_ms=40)

    def get_pan_value(self) -> str:
        """Return current value inside the PAN input."""
        return self.pan_input.input_value()

    def set_terms(self, agree: bool = True) -> None:
        """Check or uncheck the Terms & Conditions consent checkbox."""
        self.set_checkbox(self.terms_checkbox, checked=agree, step_name="agree_terms")

    def click_continue(self, wait_until_enabled: bool = True, wait_for_otp_api: bool = True) -> None:
        """Wait for autoload validation to enable Continue with PAN, click, and await OTP generation."""
        expect(self.continue_button).to_be_attached(timeout=15000)
        if wait_until_enabled:
            expect(self.continue_button).to_be_enabled(timeout=15000)

        if wait_for_otp_api:
            try:
                with self.page.expect_response(
                    lambda r: "generateotp" in r.url.lower() and r.status == 200,
                    timeout=20000,
                ):
                    self.js_click(self.continue_button, step_name="click_continue")
                return
            except Exception:
                pass
        self.js_click(self.continue_button, step_name="click_continue")

    def enter_otp(self, otp: str, expect_redirect: bool = False) -> None:
        """Enter up to 4 OTP digits into the challenge boxes."""
        expect(self.otp_digit(1)).to_be_visible(timeout=20000)
        digits = str(otp).strip()[:4]
        if expect_redirect:
            try:
                with self.page.expect_response(
                    lambda r: "validateotp" in r.url.lower(),
                    timeout=20000,
                ):
                    for idx, digit in enumerate(digits, start=1):
                        self.fill(self.otp_digit(idx), digit, step_name=f"enter_otp_{idx}")
            except Exception:
                pass
        else:
            for idx, digit in enumerate(digits, start=1):
                self.fill(self.otp_digit(idx), digit, step_name=f"enter_otp_{idx}")
        self.capture("otp_submitted")
        if expect_redirect:
            expect(self.page).not_to_have_url(re.compile(r"/login", re.I), timeout=20000)

    def login(self, pan: str, otp: str) -> None:
        """Execute full PAN + terms + OTP login flow until redirected away from /login."""
        self.enter_pan(pan)
        self.set_terms(True)
        self.click_continue(wait_until_enabled=True)
        self.enter_otp(otp, expect_redirect=True)

    def expect_continue_disabled(self) -> None:
        """Assert Continue with PAN remains disabled."""
        expect(self.continue_button).to_be_disabled(timeout=5000)

    def expect_continue_enabled(self) -> None:
        """Assert Continue with PAN becomes enabled."""
        expect(self.continue_button).to_be_enabled(timeout=10000)

    def expect_still_on_login(self) -> None:
        """Assert user has not navigated to dashboard after rejected OTP."""
        expect(self.page).not_to_have_url(re.compile(r"/dashboard", re.I), timeout=4000)
