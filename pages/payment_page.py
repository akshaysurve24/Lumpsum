"""PaymentPage POM for Netbanking mode selection, bank dropdown selection, and Proceed."""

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

    def select_netbanking(self) -> None:
        """Expand the Netbanking payment accordion if closed."""
        expect(self.netbanking_btn).to_be_attached(timeout=15000)
        state = self.netbanking_btn.get_attribute("data-state") or self.netbanking_btn.get_attribute("aria-expanded")
        if state not in ("open", "true"):
            self.js_click(self.netbanking_btn, step_name="select_netbanking")
        else:
            self.log("Netbanking section is already expanded.")

    def select_bank(self, bank_name: str = "HDFC Bank Ltd") -> None:
        """Select the designated bank from the Radix popover/dialog dropdown."""
        expect(self.bank_dropdown_trigger).to_be_attached(timeout=10000)
        trigger_text = self.bank_dropdown_trigger.inner_text().strip()
        if bank_name.lower() in trigger_text.lower():
            self.log(f"Bank '{bank_name}' is already active.")
            self.capture("bank_already_selected")
            return

        self.js_click(self.bank_dropdown_trigger, step_name="open_bank_dropdown")
        bank_opt = self.page.locator(
            f"[data-radix-popper-content-wrapper] button:has-text('{bank_name}'), "
            f"div[role='dialog'] button:has-text('{bank_name}'), "
            f"[role='option']:has-text('{bank_name}'), "
            f"button:has-text('{bank_name}')"
        ).first
        if bank_opt.count() > 0:
            self.js_click(bank_opt, step_name="select_bank_option")
        else:
            fallback_opt = self.page.locator(
                "[data-radix-popper-content-wrapper] [role='option'], "
                "[data-radix-popper-content-wrapper] button, "
                "div[role='dialog'] button"
            ).first
            expect(fallback_opt).to_be_attached(timeout=5000)
            self.js_click(fallback_opt, step_name="select_fallback_bank")

    def click_proceed(self) -> None:
        """Click Proceed to launch payment callback simulator."""
        expect(self.proceed_btn).to_be_enabled(timeout=15000)
        self.js_click(self.proceed_btn, step_name="click_proceed_to_payment")
        self.page.wait_for_load_state("domcontentloaded")

    def complete_payment_preview(self, bank_name: str = "HDFC Bank Ltd", submit_payment: bool = True) -> None:
        """Select Netbanking, choose bank, and optionally submit payment."""
        self.select_netbanking()
        self.select_bank(bank_name)
        if submit_payment:
            self.click_proceed()
