"""PaymentPage POM for Netbanking mode selection, bank dropdown selection, and Proceed."""

import json
import re
from playwright.sync_api import Locator, Page, expect

from pages.base_page import BasePage


class PaymentPage(BasePage):
    """Lumpsum payment preview page object."""

    def __init__(self, page: Page):
        super().__init__(page)
        self.netbanking_btn: Locator = page.locator(
            "button:has-text('Netbanking'), button:has(p:has-text('Netbanking'))"
        ).first
        self.bank_dropdown_trigger: Locator = page.locator(
            "button.h-16:has-text('Bank'), button.h-16:has-text('HDFC'), button.h-16:has(svg), button.h-16"
        ).first
        self.proceed_btn: Locator = (
            page.get_by_role("button", name="Proceed to payment")
            .or_(page.get_by_role("button", name="Proceed"))
            .first
        )

    def expect_on_payment_page(self, timeout: int = 20000) -> None:
        """Assert browser is on /payment and primary payment controls are attached."""
        expect(self.page).to_have_url(re.compile(r"/payment", re.I), timeout=timeout)
        expect(self.netbanking_btn).to_be_attached(timeout=timeout)
        expect(self.proceed_btn).to_be_attached(timeout=timeout)
        self.capture("payment_page_loaded")

    def select_netbanking(self) -> None:
        """Expand the Netbanking payment accordion if closed."""
        expect(self.netbanking_btn).to_be_attached(timeout=15000)
        state = self.netbanking_btn.get_attribute("data-state") or self.netbanking_btn.get_attribute("aria-expanded")
        if state not in ("open", "true"):
            self.js_click(self.netbanking_btn, step_name="select_netbanking")
        else:
            self.log("Netbanking section is already expanded.")

    def open_bank_dropdown(self) -> None:
        """Open the bank selection popover/dialog dropdown."""
        expect(self.bank_dropdown_trigger).to_be_attached(timeout=10000)
        self.js_click(self.bank_dropdown_trigger, step_name="open_bank_dropdown")
        # Wait briefly for the Radix popover/dialog container to mount before querying options
        try:
            self.page.locator(
                "[data-radix-popper-content-wrapper], div[role='dialog'], [role='listbox'], [role='option']"
            ).first.wait_for(state="attached", timeout=3000)
        except Exception:
            pass

    def select_bank(self, bank_name: str = "HDFC Bank Ltd", allow_fallback: bool = True) -> bool:
        """Select the designated bank from the Radix popover/dialog dropdown.

        Returns True if a matching bank (or allowed fallback) was selected, False otherwise.
        """
        cleaned_name = str(bank_name or "").strip()
        expect(self.bank_dropdown_trigger).to_be_attached(timeout=10000)

        if not cleaned_name:
            if not allow_fallback:
                self.capture("empty_bank_rejected")
                return False
            cleaned_name = "HDFC Bank Ltd"

        trigger_text = self.bank_dropdown_trigger.inner_text().strip()
        if cleaned_name.lower() in trigger_text.lower():
            self.log(f"Bank '{cleaned_name}' is already active.")
            self.capture("bank_already_selected")
            return True

        self.open_bank_dropdown()
        quoted = json.dumps(cleaned_name)
        scoped_selectors = [
            f"[data-radix-popper-content-wrapper] button:has-text({quoted})",
            f"div[role='dialog'] button:has-text({quoted})",
            f"[role='option']:has-text({quoted})",
        ]
        if allow_fallback:
            scoped_selectors.append(f"button:has-text({quoted})")

        bank_opt = self.page.locator(", ".join(scoped_selectors)).first
        if bank_opt.count() > 0:
            self.js_click(bank_opt, step_name="select_bank_option")
            return True

        if not allow_fallback:
            self.capture("bank_option_not_found")
            return False

        fallback_opt = self.page.locator(
            "[data-radix-popper-content-wrapper] [role='option'], "
            "[data-radix-popper-content-wrapper] button, "
            "div[role='dialog'] button"
        ).first
        expect(fallback_opt).to_be_attached(timeout=5000)
        self.js_click(fallback_opt, step_name="select_fallback_bank")
        return True

    def click_proceed(self) -> None:
        """Click Proceed to launch payment callback simulator."""
        expect(self.proceed_btn).to_be_enabled(timeout=15000)
        self.js_click(self.proceed_btn, step_name="click_proceed_to_payment")
        self.page.wait_for_load_state("domcontentloaded")

    def complete_payment_preview(
        self,
        bank_name: str = "HDFC Bank Ltd",
        submit_payment: bool = True,
        allow_fallback: bool = True,
    ) -> bool:
        """Select Netbanking, choose bank, and optionally submit payment."""
        self.select_netbanking()
        selected = self.select_bank(bank_name, allow_fallback=allow_fallback)
        if not selected:
            return False
        if submit_payment:
            self.click_proceed()
        return True

    def expect_bank_selected(self, bank_name: str) -> None:
        """Assert selected bank text appears on the bank dropdown trigger."""
        cleaned = str(bank_name).strip()
        expect(self.bank_dropdown_trigger).to_contain_text(re.compile(re.escape(cleaned), re.I), timeout=8000)
        self.capture("bank_selected_assert")

    def expect_bank_not_available(self, bank_name: str) -> None:
        """Assert an invalid/unavailable bank cannot be selected and user stays on /payment."""
        found = self.select_bank(bank_name=bank_name, allow_fallback=False)
        assert not found, f"Unexpectedly matched unavailable bank option '{bank_name}'"
        self.expect_still_on_payment_page()

    def expect_proceed_enabled(self) -> None:
        """Assert Proceed button is visible and enabled."""
        expect(self.proceed_btn).to_be_enabled(timeout=10000)
        self.capture("proceed_enabled_assert")

    def expect_proceed_disabled(self) -> None:
        """Assert Proceed button remains disabled."""
        expect(self.proceed_btn).to_be_disabled(timeout=5000)
        self.capture("proceed_disabled_assert")

    def expect_still_on_payment_page(self) -> None:
        """Assert browser remains on /payment and did not navigate away."""
        expect(self.page).to_have_url(re.compile(r"/payment", re.I), timeout=5000)
        self.capture("still_on_payment_page_assert")
