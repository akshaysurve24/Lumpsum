"""DashboardPage POM for regulatory modal handling and Transact -> Lumpsum navigation."""

from playwright.sync_api import Locator, Page, expect

from pages.base_page import BasePage


class DashboardPage(BasePage):
    """Investor dashboard page object."""

    def __init__(self, page: Page):
        super().__init__(page)
        self.dismiss_nominee_btn: Locator = page.get_by_role("button", name="I don't want to add a nominee").first
        self.transact_btn: Locator = page.locator("button:has-text('Transact') >> visible=true").first
        self.lumpsum_menu_item: Locator = (
            page.locator("button[role='menuitem']:has-text('Lumpsum') >> visible=true")
            .or_(page.get_by_role("menuitem", name="Lumpsum"))
            .first
        )
        self.lumpsum_fallback_btn: Locator = page.locator("button:has-text('Lumpsum') >> visible=true").first

    def dismiss_nominee_popup_if_present(self, timeout: int = 6000) -> None:
        """Wait briefly for nominee regulatory modal, screenshot while visible, and dismiss it."""
        try:
            self.dismiss_nominee_btn.wait_for(state="visible", timeout=timeout)
        except Exception:
            self.log("No nominee popup detected.")
            return

        self.capture("nominee_popup_displayed")
        self.click(self.dismiss_nominee_btn, step_name="nominee_popup_dismissed")
        expect(self.dismiss_nominee_btn).to_be_hidden(timeout=5000)

    def click_transact(self) -> None:
        """Open the Transact action menu."""
        expect(self.transact_btn).to_be_visible(timeout=20000)
        self.js_click(self.transact_btn, step_name="click_transact")

    def click_lumpsum(self) -> None:
        """Select Lumpsum from the Transact menu and wait for navigation."""
        try:
            self.lumpsum_menu_item.wait_for(state="attached", timeout=5000)
            self.js_click(self.lumpsum_menu_item, step_name="select_lumpsum_menu")
        except Exception:
            self.js_click(self.lumpsum_fallback_btn, step_name="select_lumpsum_fallback")
        self.page.wait_for_load_state("domcontentloaded")

    def initiate_lumpsum_journey(self) -> None:
        """Dismiss optional nominee popup and navigate via Transact -> Lumpsum."""
        self.dismiss_nominee_popup_if_present()
        self.click_transact()
        self.click_lumpsum()
