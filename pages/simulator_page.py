"""SimulatorPage POM for BillDesk callback simulation (Success / Failure)."""

import re
from playwright.sync_api import Locator, Page, expect

from pages.base_page import BasePage


class SimulatorPage(BasePage):
    """Third-party payment callback simulator page object."""

    def __init__(self, page: Page):
        super().__init__(page)
        self.status_dropdown: Locator = page.locator("select#status, select[name='status']").first
        self.submit_button: Locator = (
            page.locator("input[type='submit'][value='Submit'], input[type='submit']")
            .or_(page.get_by_role("button", name="Submit"))
            .first
        )

    def wait_for_simulator_page(self, timeout: int = 30000) -> None:
        """Wait until the browser lands on the callback simulator page and dropdown renders."""
        try:
            expect(self.page).to_have_url(
                re.compile(r"billdesk|websimulator|callbacksimulator|simulator", re.I),
                timeout=timeout,
            )
        except AssertionError:
            pass
        expect(self.status_dropdown).to_be_attached(timeout=timeout)
        self.capture("simulator_loaded")

    def select_status(self, status: str = "Success") -> None:
        """Select callback outcome ('Success' or 'Failure') by visible label."""
        self.select_by_label(self.status_dropdown, label=status, step_name=f"simulator_select_{status.lower()}")

    def click_submit(self) -> None:
        """Submit the simulator callback and wait for redirect back to portal."""
        expect(self.submit_button).to_be_attached(timeout=10000)
        self.click(self.submit_button, step_name="simulator_click_submit")
        try:
            expect(self.page).not_to_have_url(re.compile(r"billdesk|websimulator", re.I), timeout=25000)
        except AssertionError:
            self.page.wait_for_load_state("domcontentloaded")

    def handle_simulator(self, status: str = "Success", timeout: int = 30000) -> None:
        """Execute full payment simulator callback selection and submission."""
        self.wait_for_simulator_page(timeout=timeout)
        self.select_status(status=status)
        self.click_submit()
