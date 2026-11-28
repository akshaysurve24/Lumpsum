"""Static JSON test data loader and Pytest parameterization builder for tests/."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"


def load_json_cases(filename: str, category: Optional[str] = None, only_enabled: bool = True) -> List[Dict[str, Any]]:
    """Read and validate test case definitions from a JSON file inside data/."""
    file_path = DATA_DIR / filename
    if not file_path.exists():
        raise FileNotFoundError(f"JSON test data file not found: {file_path}")

    with file_path.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)

    if not isinstance(payload, list):
        raise ValueError(f"Expected JSON array of test cases in {file_path}")

    cases: List[Dict[str, Any]] = []
    for idx, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Invalid test case entry #{idx} in {file_path}: expected object")
        for required_key in ("tc_id", "category", "test_name", "inputs", "expected"):
            if required_key not in item:
                raise ValueError(f"Test case #{idx} in {file_path} missing required field '{required_key}'")
        if only_enabled and not item.get("enabled", True):
            continue
        if category and str(item["category"]).strip().lower() != category.strip().lower():
            continue
        cases.append(item)

    return cases


def build_pytest_params(filename: str, category: Optional[str] = None) -> List[Any]:
    """Convert JSON test case objects into pytest.param entries with category & tag markers."""
    params = []
    for case in load_json_cases(filename=filename, category=category, only_enabled=True):
        tc_id = str(case["tc_id"])
        cat_mark = getattr(pytest.mark, str(case["category"]).strip().lower())
        marks = [cat_mark]
        for tag in case.get("tags", []):
            tag_name = str(tag).strip().lower()
            if tag_name and tag_name != str(case["category"]).strip().lower():
                marks.append(getattr(pytest.mark, tag_name))
        params.append(pytest.param(case, id=tc_id, marks=marks))
    return params
