"""Dynamic test data generator strictly restricted to scripts/ visual debugging runs.

Tests under tests/ must use deterministic static JSON data from data/*.json only.
"""

import os
import random
import string
from datetime import datetime
from typing import Dict
from faker import Faker

_faker = Faker("en_IN")


def _guard_scripts_only() -> None:
    """Prevent accidental dynamic data usage inside deterministic pytest suites."""
    if os.getenv("PYTEST_CURRENT_TEST"):
        raise RuntimeError(
            "utils/data_generator.py is strictly restricted to scripts/ visual runs. "
            "tests/ must use static data from data/*.json."
        )


def generate_unique_lumpsum_amount(min_val: int = 1000, max_val: int = 25000, step: int = 500) -> str:
    """Generate a unique valid Lumpsum investment amount within scheme bounds."""
    _guard_scripts_only()
    choices = list(range(min_val, max_val + 1, step))
    return str(random.choice(choices))


def generate_run_tag(prefix: str = "VISUAL") -> str:
    """Generate a collision-free run tag with timestamp and short random suffix."""
    _guard_scripts_only()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
    return f"{prefix}_{ts}_{suffix}"


def generate_investor_metadata() -> Dict[str, str]:
    """Generate synthetic investor metadata for visual debug run tagging and Allure parameters."""
    _guard_scripts_only()
    return {
        "run_tag": generate_run_tag("ABSLMF"),
        "synthetic_name": _faker.name(),
        "synthetic_email": _faker.email(),
        "synthetic_mobile": f"{random.choice(['9', '8', '7', '6'])}{''.join(random.choices(string.digits, k=9))}",
        "synthetic_reference": _faker.bothify(text="REF-####-????").upper(),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def generate_mock_pan() -> str:
    """Generate a syntactically valid mock PAN string (5 letters, 4 digits, 1 letter)."""
    _guard_scripts_only()
    letters_1 = "".join(random.choices(string.ascii_uppercase, k=3))
    entity_char = random.choice(["P", "C", "H", "F", "A", "T", "B", "L", "J", "G"])
    letter_5 = random.choice(string.ascii_uppercase)
    digits = "".join(random.choices(string.digits, k=4))
    last_letter = random.choice(string.ascii_uppercase)
    return f"{letters_1}{entity_char}{letter_5}{digits}{last_letter}"
