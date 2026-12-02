"""SuccessPage POM for order confirmation verification and post-order navigation."""

import re
from playwright.sync_api import Locator, Page, expect

from pages.base_page import BasePage

TRANSACTION_REF_PATTERN = re.compile(
    r"Transaction\s*Reference\s*No\.?\s*:?\s*([A-Za-z0-9][A-Za-z0-9_-]{2,})",
    re.IGNORECASE,
)


class SuccessPage(BasePage):
    """Order confirmation success screen page object."""

    def __init__(self, page: Page):
        super().__init__(page)
        self.track_status_btn: Locator = (
            page.get_by_role("button", name="Track Status")
            .or_(page.locator("button[aria-label='Track Status'], button:has-text('Track Status')"))
            .first
        )
        self.back_to_home_btn: Locator = (
            page.get_by_role("button", name="Back to Home")
            .or_(page.locator("button[aria-label='Back to Home'], button:has-text('Back to Home')"))
            .first
        )
        self.transaction_ref_label: Locator = page.get_by_text(
            re.compile(r"Transaction\s*Reference\s*No\.?", re.IGNORECASE)
        ).first
        
    @property
    def track_popup_close(self) -> Locator:
        return self.page.get_by_role("button", name="Close dialog").first

    def verify_success_page(self, timeout: int = 30000) -> None:
        """Assert order confirmation screen rendered with Track Status action."""
        expect(self.track_status_btn).to_be_visible(timeout=timeout)
        self.capture("order_success_confirmed")

    def extract_transaction_number(self, timeout: int = 10000) -> str:
        """Wait for and extract the unique Transaction Reference No. from the success page."""
        # Wait until both the label and an alphanumeric reference value are rendered in the DOM.
        expect(self.page.locator("body")).to_contain_text(TRANSACTION_REF_PATTERN, timeout=timeout)

        candidates = []
        if self.transaction_ref_label.count() > 0:
            for loc in (
                self.transaction_ref_label,
                self.transaction_ref_label.locator("xpath=.."),
                self.transaction_ref_label.locator("xpath=../.."),
            ):
                try:
                    candidates.append(loc.inner_text())
                except Exception:
                    pass
        candidates.append(self.page.locator("body").inner_text())

        for text in candidates:
            match = TRANSACTION_REF_PATTERN.search(text or "")
            if match:
                txn = match.group(1).strip()
                self.log(f"Extracted transaction reference number: {txn}")
                self.capture("transaction_reference_extracted")
                return txn

        raise AssertionError("Could not extract 'Transaction Reference No.' value from SuccessPage.")

    def click_track_status(self) -> None:
        """Click Track Status to inspect order tracking details."""
        expect(self.track_status_btn).to_be_visible(timeout=10000)
        self.js_click(self.track_status_btn, step_name="click_track_status")
    
    def close_track_status(self) -> None:
        """Click the Close dialog button on the Track Status popup."""
        self.log("Closing 'Track Status popup'")
        expect(self.track_popup_close).to_be_visible(timeout=15000)
        expect(self.track_popup_close).to_be_enabled(timeout=15000)
        self.track_popup_close.click()
        self.capture("track_status_popup_close")

    def click_back_to_home(self) -> None:
        """Click Back to Home to return to investor dashboard."""
        expect(self.back_to_home_btn).to_be_visible(timeout=10000)
        self.js_click(self.back_to_home_btn, step_name="click_back_to_home")
        try:
            expect(self.page).not_to_have_url(re.compile(r"/success", re.I), timeout=15000)
        except AssertionError:
            pass
        self.capture("back_to_home_completed")
