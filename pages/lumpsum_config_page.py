"""LumpsumConfigPage POM for scheme selection, amount, folio picker, consent, and OTP."""

import re
from playwright.sync_api import Locator, Page, expect

from pages.base_page import BasePage


class LumpsumConfigPage(BasePage):
    """Lumpsum investment configuration screen page object."""

    def __init__(self, page: Page):
        super().__init__(page)
        self.lumpsum_tab: Locator = page.get_by_role("radio", name="Lumpsum").first
        self.amount_input: Locator = page.locator(
            "input[type='tel'], input[inputmode='numeric'], input[placeholder='0']"
        ).first
        self.folio_toggle_btn: Locator = page.locator("button[aria-label='Toggle folio list']").first
        self.change_folio_btn: Locator = page.get_by_role("button", name="Change Folio").first
        self.terms_checkbox: Locator = page.get_by_role("checkbox").last
        self.start_investing_btn: Locator = page.get_by_role("button", name="Start Investing").first

    def otp_digit(self, index: int) -> Locator:
        """Locate 1-based confirmation OTP digit input."""
        return (
            self.page.get_by_role("textbox", name=f"OTP digit {index}")
            .or_(self.page.locator(f"input[aria-label='OTP digit {index}']"))
            .first
        )

    def ensure_on_scheme_page(self, scheme_config_url: str, scheme_code: str = "51Z") -> None:
        """Navigate directly to the target scheme Lumpsum configuration page if not already there."""
        current = self.page.url.lower()
        if scheme_code.lower() not in current or "lumpsum" not in current:
            self.navigate(scheme_config_url, step_name="lumpsum_scheme_page")
        expect(self.amount_input).to_be_attached(timeout=20000)

    def select_lumpsum_tab(self) -> None:
        """Ensure the Lumpsum mode radio tab is active."""
        self.lumpsum_tab.wait_for(state="attached", timeout=10000)
        if self.lumpsum_tab.get_attribute("aria-checked") != "true":
            self.js_click(self.lumpsum_tab, step_name="select_lumpsum_tab")
            expect(self.lumpsum_tab).to_have_attribute("aria-checked", "true", timeout=5000)

    def enter_investment_amount(self, amount: str) -> None:
        """Enter Lumpsum investment amount sequentially for reactive validation."""
        expect(self.amount_input).to_be_attached(timeout=15000)
        self.fill(self.amount_input, str(amount), step_name="entered_investment_amount", sequential=True, delay_ms=40)

    def get_amount_value(self) -> str:
        """Return the current raw value inside the investment amount field."""
        expect(self.amount_input).to_be_attached(timeout=10000)
        return self.amount_input.input_value()

    def select_folio(self, folio_number: str) -> None:
        """Select the target folio number from the folio picker."""
        target = str(folio_number).strip()
        if not target or target == "-":
            return

        # Skip opening if the folio trigger itself already shows the target folio
        try:
            self.folio_toggle_btn.wait_for(state="attached", timeout=5000)
            if target in self.folio_toggle_btn.inner_text():
                self.log(f"Target folio {target} is already selected.")
                return
        except Exception:
            pass

        if self.change_folio_btn.count() > 0:
            self.js_click(self.change_folio_btn, step_name="open_change_folio")
        elif self.folio_toggle_btn.count() > 0:
            self.js_click(self.folio_toggle_btn, step_name="open_folio_list")

        folio_option = (
            self.page.locator(f"div[role='dialog'] :text('{target}'), [data-radix-popper-content-wrapper] :text('{target}')")
            .or_(self.page.get_by_text(target))
            .last
        )
        folio_option.wait_for(state="attached", timeout=8000)
        self.js_click(folio_option, step_name=f"selected_folio_{target}")

    def set_terms(self, agree: bool = True) -> None:
        """Set the Lumpsum terms and conditions checkbox."""
        self.set_checkbox(self.terms_checkbox, checked=agree, step_name="accept_lumpsum_terms")

    def click_start_investing(self, wait_until_enabled: bool = True, wait_for_otp_api: bool = True) -> None:
        """Wait for Start Investing to become enabled, click it, and await OTP generation."""
        expect(self.start_investing_btn).to_be_attached(timeout=15000)
        if wait_until_enabled:
            expect(self.start_investing_btn).to_be_enabled(timeout=15000)
        if wait_for_otp_api:
            try:
                with self.page.expect_response(
                    lambda r: "generateotp" in r.url.lower() and r.status == 200,
                    timeout=20000,
                ):
                    self.js_click(self.start_investing_btn, step_name="click_start_investing")
                return
            except Exception:
                pass
        self.js_click(self.start_investing_btn, step_name="click_start_investing")

    def enter_confirmation_otp(self, otp: str, expect_payment_redirect: bool = False) -> None:
        """Fill the 4-digit confirmation OTP modal."""
        expect(self.otp_digit(1)).to_be_visible(timeout=20000)
        for idx, digit in enumerate(str(otp).strip()[:4], start=1):
            self.fill(self.otp_digit(idx), digit, step_name=f"lumpsum_otp_{idx}")
        self.capture("lumpsum_otp_submitted")
        if expect_payment_redirect:
            expect(self.page).to_have_url(re.compile(r"/payment", re.I), timeout=25000)

    def apply_inputs(self, amount: str, folio_number: str = "", accept_terms: bool = True) -> None:
        """Select Lumpsum tab, enter amount, choose folio, and set terms consent."""
        self.select_lumpsum_tab()
        self.enter_investment_amount(amount)
        self.select_folio(folio_number)
        self.set_terms(accept_terms)

    def configure_and_submit(self, amount: str, folio_number: str, otp: str) -> None:
        """Complete full Lumpsum configuration and OTP confirmation."""
        self.apply_inputs(amount=amount, folio_number=folio_number, accept_terms=True)
        self.click_start_investing(wait_until_enabled=True)
        self.enter_confirmation_otp(otp, expect_payment_redirect=True)

    def expect_start_investing_disabled_or_warning(self) -> None:
        """Assert Start Investing is disabled or an amount/minimum validation error is shown."""
        warning = self.page.locator("text=/minimum/i, .text-status-red, [aria-invalid='true']").first
        if self.start_investing_btn.is_disabled():
            self.capture("start_investing_disabled_assert")
            return
        expect(warning).to_be_visible(timeout=5000)
        self.capture("validation_warning_assert")

    def expect_start_investing_disabled(self) -> None:
        """Assert Start Investing button remains disabled."""
        expect(self.start_investing_btn).to_be_disabled(timeout=5000)
        self.capture("start_investing_disabled_assert")

    def expect_start_investing_enabled(self) -> None:
        """Assert Start Investing button is enabled for valid boundary inputs."""
        expect(self.start_investing_btn).to_be_enabled(timeout=8000)
        self.capture("start_investing_enabled_assert")

    def expect_not_on_payment_page(self) -> None:
        """Assert invalid confirmation OTP blocks navigation to /payment."""
        expect(self.page).not_to_have_url(re.compile(r"/payment", re.I), timeout=4000)
        self.capture("otp_blocked_payment_assert")

    def expect_lumpsum_tab_selected(self) -> None:
        """Assert the Lumpsum radio tab is active."""
        expect(self.lumpsum_tab).to_have_attribute("aria-checked", "true", timeout=5000)
        self.capture("lumpsum_tab_selected_assert")

    def expect_folio_displayed(self, folio_number: str) -> None:
        """Assert the selected folio number is displayed on the folio selector or page."""
        target = str(folio_number).strip()
        if not target or target == "-":
            return
        # Match folio_toggle_btn only when it contains the folio text, else fall back to page text
        folio_loc = self.folio_toggle_btn.filter(has_text=target).or_(self.page.get_by_text(target)).first
        expect(folio_loc).to_be_visible(timeout=8000)
        self.capture(f"folio_displayed_{target}")

    def expect_amount_sanitized_or_rejected(self, forbidden_chars: str = "") -> None:
        """Assert disallowed characters are stripped or Start Investing stays blocked."""
        current = self.get_amount_value()
        has_forbidden = any(ch in current for ch in str(forbidden_chars)) if forbidden_chars else False
        if not has_forbidden and (not current or self.start_investing_btn.is_disabled()):
            self.capture("amount_sanitized_assert")
            return
        self.expect_start_investing_disabled_or_warning()
