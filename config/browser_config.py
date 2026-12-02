"""Multi-browser configuration, deterministic test alternation, and session browser pooling."""

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
import pytest
from playwright.sync_api import Browser, Playwright

BROWSER_CHROME = "chrome"
BROWSER_EDGE = "edge"
SUPPORTED_BROWSERS = (BROWSER_CHROME, BROWSER_EDGE)
BROWSER_MODES = ("alternate", "chrome", "chromium", "edge")

_BROWSER_ALIASES: Dict[str, tuple[str, ...]] = {
    "chrome": (BROWSER_CHROME,),
    "chromium": (BROWSER_CHROME,),
    "edge": (BROWSER_EDGE,),
    "msedge": (BROWSER_EDGE,),
    "both": (BROWSER_CHROME, BROWSER_EDGE),
    "all": (BROWSER_CHROME, BROWSER_EDGE),
}

_DISPLAY_NAMES: Dict[str, str] = {
    BROWSER_CHROME: "Chrome",
    BROWSER_EDGE: "Edge",
    "chromium": "Chrome",
    "firefox": "Firefox",
    "webkit": "WebKit",
}


def normalize_browser_mode(mode: Optional[str]) -> str:
    """Validate and normalize --browser-mode CLI value ('chromium' aliases to 'chrome')."""
    cleaned = (mode or "alternate").strip().lower()
    if cleaned not in BROWSER_MODES:
        raise ValueError(
            f"Unsupported --browser-mode '{mode}'. Allowed values: {', '.join(BROWSER_MODES)}."
        )
    return BROWSER_CHROME if cleaned == "chromium" else cleaned


def resolve_case_browsers(
    raw_browser: Any,
    tc_id: str = "",
    file_name: str = "",
) -> Optional[List[str]]:
    """Parse optional JSON 'browser' field ('chromium', 'edge', 'both', or list) into targets.

    Returns None when omitted/empty so caller falls back to --browser-mode alternation.
    """
    if raw_browser is None:
        return None

    tokens: List[str]
    if isinstance(raw_browser, str):
        cleaned = raw_browser.strip().lower()
        if not cleaned:
            return None
        tokens = [part.strip().lower() for part in cleaned.split(",") if part.strip()]
    elif isinstance(raw_browser, (list, tuple)):
        tokens = [str(part).strip().lower() for part in raw_browser if str(part).strip()]
        if not tokens:
            return None
    else:
        raise ValueError(
            f"Invalid 'browser' field type in {file_name or 'JSON'} ({tc_id or 'case'}): {raw_browser!r}"
        )

    resolved: List[str] = []
    for token in tokens:
        mapped = _BROWSER_ALIASES.get(token)
        if mapped is None:
            raise ValueError(
                f"Unsupported browser '{token}' in {file_name or 'JSON'} ({tc_id or 'case'}). "
                "Allowed values: 'chromium', 'chrome', 'edge', 'both', or a list of them."
            )
        for target in mapped:
            if target not in resolved:
                resolved.append(target)
    return resolved


def _case_target_browser(item: pytest.Item) -> Optional[str]:
    """Read JSON-pinned '_target_browser' from a parametrized item if present."""
    callspec = getattr(item, "callspec", None)
    if callspec and "case" in callspec.params and isinstance(callspec.params["case"], dict):
        target = callspec.params["case"].get("_target_browser")
        if target in SUPPORTED_BROWSERS:
            return str(target)
    return None


def browser_display_name(browser_key: str) -> str:
    """Return human-readable browser label for Allure reports and execution logs."""
    key = (browser_key or BROWSER_CHROME).strip().lower()
    return _DISPLAY_NAMES.get(key, key.capitalize())


def is_test_in_tests_dir(item: pytest.Item, tests_dir: Path) -> bool:
    """Return True when the collected pytest Item belongs to the tests/ directory."""
    try:
        item_path = Path(str(item.fspath)).resolve()
        resolved_tests = tests_dir.resolve()
        return resolved_tests == item_path or resolved_tests in item_path.parents
    except Exception:
        return False


def _canonical_sort_key(item: pytest.Item, tests_dir: Path, original_idx: int) -> tuple[str, int, int]:
    """Build a deterministic sort key (relative path, function line, original index).

    Ensures alternation across tests/ stays identical regardless of CLI file order,
    -k/-m filtering, or parallel xdist worker scheduling.
    """
    resolved_tests = tests_dir.resolve()
    try:
        rel_path = str(Path(str(item.fspath)).resolve().relative_to(resolved_tests)).replace("\\", "/").lower()
    except Exception:
        rel_path = str(item.nodeid).lower()

    func = getattr(item, "function", None)
    code = getattr(func, "__code__", None)
    first_lineno = int(getattr(code, "co_firstlineno", 0) or 0)
    return (rel_path, first_lineno, original_idx)


def assign_browsers_for_items(
    items: Sequence[pytest.Item],
    mode: str,
    tests_dir: Path,
) -> Dict[str, str]:
    """Assign Chrome/Edge deterministically to collected pytest items and store on each Item."""
    normalized_mode = normalize_browser_mode(mode)
    assignments: Dict[str, str] = {}

    tests_items = [
        (idx, item)
        for idx, item in enumerate(items)
        if is_test_in_tests_dir(item, tests_dir)
    ]

    if normalized_mode == "alternate":
        tests_items.sort(key=lambda pair: _canonical_sort_key(pair[1], tests_dir, pair[0]))
        unpinned_seq_idx = 0
        for _orig_idx, item in tests_items:
            pinned = _case_target_browser(item)
            if pinned is not None:
                assigned = pinned
            else:
                assigned = BROWSER_CHROME if unpinned_seq_idx % 2 == 0 else BROWSER_EDGE
                unpinned_seq_idx += 1
            setattr(item, "_assigned_browser", assigned)
            assignments[item.nodeid] = assigned
    else:
        for _orig_idx, item in tests_items:
            setattr(item, "_assigned_browser", normalized_mode)
            assignments[item.nodeid] = normalized_mode

    for item in items:
        if not hasattr(item, "_assigned_browser"):
            default_key = BROWSER_EDGE if normalized_mode == BROWSER_EDGE else BROWSER_CHROME
            setattr(item, "_assigned_browser", default_key)
            assignments[item.nodeid] = default_key

    return assignments


class BrowserPool:
    """Session-scoped pool that lazily launches and reuses Chrome and Edge Browser instances."""

    def __init__(
        self,
        playwright: Playwright,
        base_launch_args: Optional[Dict[str, Any]] = None,
        cli_browser_name: str = "chromium",
    ) -> None:
        self._playwright = playwright
        self._base_launch_args: Dict[str, Any] = dict(base_launch_args or {})
        self._cli_browser_name = (cli_browser_name or "chromium").strip().lower()
        self._browsers: Dict[str, Browser] = {}
        self._lock = threading.Lock()

    def get_browser(self, browser_key: str) -> Browser:
        """Return a cached Browser instance for browser_key, launching once on first use."""
        normalized_key = (browser_key or BROWSER_CHROME).strip().lower()
        allowed_keys = SUPPORTED_BROWSERS + (("firefox", "webkit") if self._cli_browser_name in ("firefox", "webkit") else ())
        if normalized_key not in allowed_keys:
            raise ValueError(
                f"Unsupported target browser '{browser_key}'. Expected one of {allowed_keys}."
            )

        with self._lock:
            existing = self._browsers.get(normalized_key)
            if existing is not None and existing.is_connected():
                return existing

            launched = self._launch_browser(normalized_key)
            self._browsers[normalized_key] = launched
            return launched

    def _launch_browser(self, browser_key: str) -> Browser:
        """Launch Chromium/Chrome or Microsoft Edge honoring --headed, --slowmo, and launch args."""
        # Respect explicit non-Chromium --browser flags (firefox/webkit) if passed via pytest-playwright.
        if self._cli_browser_name in ("firefox", "webkit"):
            browser_type = getattr(self._playwright, self._cli_browser_name)
            return browser_type.launch(**self._base_launch_args)

        launch_args = dict(self._base_launch_args)
        if "args" in launch_args and isinstance(launch_args["args"], list):
            launch_args["args"] = list(launch_args["args"])

        if browser_key == BROWSER_EDGE:
            launch_args["channel"] = "msedge"

        try:
            return self._playwright.chromium.launch(**launch_args)
        except Exception as exc:
            if browser_key == BROWSER_EDGE:
                raise RuntimeError(
                    "Failed to launch Microsoft Edge (channel='msedge'). "
                    "Verify Microsoft Edge is installed on this machine or pass --browser-mode=chrome. "
                    f"Original error: {exc}"
                ) from exc
            raise RuntimeError(
                f"Failed to launch Chrome/Chromium with args={launch_args}. Original error: {exc}"
            ) from exc

    def close_all(self) -> None:
        """Close all pooled Browser instances cleanly at the end of the pytest session."""
        with self._lock:
            for browser in list(self._browsers.values()):
                try:
                    if browser.is_connected():
                        browser.close()
                except Exception:
                    pass
            self._browsers.clear()
