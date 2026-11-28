"""SuccessPage POM for order confirmation verification and post-order navigation."""

import re
from playwright.sync_api import Locator, Page, expect

from pages.base_page import BasePage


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

    def verify_success_page(self, timeout: int = 30000) -> None:
        """Assert order confirmation screen rendered with Track Status action."""
        expect(self.track_status_btn).to_be_visible(timeout=timeout)
        self.capture("order_success_confirmed")

    def click_track_status(self) -> None:
        """Click Track Status to inspect order tracking details."""
        expect(self.track_status_btn).to_be_visible(timeout=10000)
        self.js_click(self.track_status_btn, step_name="click_track_status")

    def click_back_to_home(self) -> None:
        """Click Back to Home to return to investor dashboard."""
        expect(self.back_to_home_btn).to_be_visible(timeout=10000)
        self.js_click(self.back_to_home_btn, step_name="click_back_to_home")
        try:
            expect(self.page).not_to_have_url(re.compile(r"/success", re.I), timeout=15000)
        except AssertionError:
            pass
        self.capture("back_to_home_completed")
