"""Environment test data loader strictly restricted to scripts/ visual debugging runs.

Reads extracted test data from config/.env without mutating global os.environ for pytest tests/.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = PROJECT_ROOT / "config" / ".env"


@dataclass(frozen=True)
class ScriptEnvData:
    """Typed test data and visual runner settings loaded from config/.env."""

    env: str
    base_url: Optional[str]
    simulator_url: Optional[str]
    pan: str
    otp: str
    scheme_name: str
    scheme_code: str
    scheme_slug: str
    amount: str
    folio_number: str
    alt_folio_number: str
    folio_holder_name: str
    payment_mode: str
    bank_name: str
    account_masked: str
    simulator_status: str
    enable_payment_submission: bool
    headless: bool
    slow_mo: int
    timeout_ms: int


def _guard_against_pytest_tests() -> None:
    """Enforce that .env extracted test data is never consumed inside pytest test suites."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        raise RuntimeError(
            "config/.env test data is strictly restricted to scripts/ visual runs. "
            "Tests in tests/ must consume static JSON files from data/."
        )


def _as_bool(value: Optional[str], default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _as_int(value: Optional[str], default: int) -> int:
    try:
        return int(str(value).strip()) if value is not None and str(value).strip() else default
    except ValueError:
        return default


def load_script_env(env_path: Optional[Path] = None) -> ScriptEnvData:
    """Load extracted test data and browser visual settings from config/.env for scripts/."""
    _guard_against_pytest_tests()
    target = env_path or DEFAULT_ENV_PATH
    if not target.exists():
        raise FileNotFoundError(
            f"Missing environment file: {target}. Copy config/.env.example to config/.env first."
        )

    raw = dotenv_values(target)
    active_env = (raw.get("ENV") or "UAT").strip().upper()
    base_url = raw.get("PROD_BASE_URL") if active_env == "PROD" else raw.get("UAT_BASE_URL")

    return ScriptEnvData(
        env=active_env,
        base_url=base_url.strip() if base_url else None,
        simulator_url=(raw.get("BILLDESK_SIMULATOR_URL") or "").strip() or None,
        pan=(raw.get("LUMPSUM_PAN") or "").strip(),
        otp=(raw.get("LUMPSUM_OTP") or "").strip(),
        scheme_name=(raw.get("LUMPSUM_SCHEME_NAME") or "Aditya Birla Sun Life Flexi Cap Fund").strip(),
        scheme_code=(raw.get("LUMPSUM_SCHEME_CODE") or "51Z").strip(),
        scheme_slug=(raw.get("LUMPSUM_SCHEME_SLUG") or "AEF").strip(),
        amount=(raw.get("LUMPSUM_AMOUNT") or "8500").strip(),
        folio_number=(raw.get("LUMPSUM_FOLIO_NUMBER") or "").strip(),
        alt_folio_number=(raw.get("LUMPSUM_ALT_FOLIO_NUMBER") or "").strip(),
        folio_holder_name=(raw.get("LUMPSUM_FOLIO_HOLDER_NAME") or "").strip(),
        payment_mode=(raw.get("LUMPSUM_PAYMENT_MODE") or "Netbanking").strip(),
        bank_name=(raw.get("LUMPSUM_BANK_NAME") or "HDFC Bank Ltd").strip(),
        account_masked=(raw.get("LUMPSUM_ACCOUNT_MASKED") or "").strip(),
        simulator_status=(raw.get("LUMPSUM_SIMULATOR_STATUS") or "Success").strip(),
        enable_payment_submission=_as_bool(raw.get("LUMPSUM_ENABLE_PAYMENT_SUBMISSION"), True),
        headless=_as_bool(raw.get("HEADLESS"), False),
        slow_mo=_as_int(raw.get("SLOW_MO"), 500),
        timeout_ms=_as_int(raw.get("TIMEOUT"), 30000),
    )
