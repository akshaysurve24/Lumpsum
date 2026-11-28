"""Centralized URL and route resolution for UAT and PROD environments."""

from dataclasses import dataclass
from typing import Dict, Optional


ENV_DOMAINS: Dict[str, str] = {
    "UAT": "https://investoruat.abslmfbeta.com",
    "PROD": "https://mutualfund.adityabirlacapital.com",
}

PORTAL_PREFIX = "/mf-investor"
DEFAULT_BILLDESK_SIMULATOR_URL = "https://uat1.billdesk.com/u2/websimulator/enach/callbackSimulator"


@dataclass(frozen=True)
class AppURLs:
    """Resolved environment URLs and dynamic route builders."""

    env: str
    base_domain: str
    base_url: str
    login_url: str
    dashboard_url: str
    explore_funds_url: str
    billdesk_simulator_url: str

    def lumpsum_config_url(self, scheme_slug: str = "AEF", scheme_code: str = "51Z") -> str:
        """Build direct Lumpsum investment configuration URL for a scheme."""
        return f"{self.base_url}/invest/lumpsum/{scheme_slug}?investMode=lumpsum&schemeCode={scheme_code}"

    def payment_url(self, scheme_slug: str = "AEF") -> str:
        """Build payment preview URL for a scheme in Lumpsum mode."""
        return f"{self.base_url}/invest/lumpsum/{scheme_slug}/payment?investMode=lumpsum"

    def success_url(self, scheme_slug: str = "AEF") -> str:
        """Build order confirmation success URL for a scheme in Lumpsum mode."""
        return f"{self.base_url}/invest/lumpsum/{scheme_slug}/success"


def resolve_urls(
    env: str = "UAT",
    base_url_override: Optional[str] = None,
    simulator_url_override: Optional[str] = None,
) -> AppURLs:
    """Resolve centralized URLs for the specified environment (defaults to UAT)."""
    normalized_env = (env or "UAT").strip().upper()
    if normalized_env not in ENV_DOMAINS:
        normalized_env = "UAT"

    base_domain = ENV_DOMAINS[normalized_env].rstrip("/")
    if base_url_override:
        cleaned = base_url_override.strip().rstrip("/")
        base_url = cleaned
        if cleaned.endswith(PORTAL_PREFIX):
            base_domain = cleaned[: -len(PORTAL_PREFIX)]
        else:
            base_domain = cleaned
    else:
        base_url = f"{base_domain}{PORTAL_PREFIX}"

    simulator_url = (simulator_url_override or DEFAULT_BILLDESK_SIMULATOR_URL).strip()

    return AppURLs(
        env=normalized_env,
        base_domain=base_domain,
        base_url=base_url,
        login_url=f"{base_url}/login",
        dashboard_url=f"{base_url}/dashboard",
        explore_funds_url=f"{base_url}/explore-funds?investMode=lumpsum&plan=direct&category=all-funds&sort=returns_3y",
        billdesk_simulator_url=simulator_url,
    )
