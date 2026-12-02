"""Step-by-step execution logger, /api-only network logger, and logs/history/ archiver."""

import json
import logging
import os
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from playwright.sync_api import Page, Request, Response

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = PROJECT_ROOT / "logs"
HISTORY_DIR = LOGS_DIR / "history"

_LOG_LOCK = threading.Lock()
_ENV_EXEC_LOG = "AUTOMATION_EXEC_LOG_PATH"
_ENV_API_LOG = "AUTOMATION_API_LOG_PATH"

SENSITIVE_KEYS = {
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "authorization",
    "auth",
    "password",
    "passwd",
    "secret",
    "apikey",
    "api_key",
    "otp",
    "pan",
    "pannumber",
    "pan_number",
    "mobile",
    "mobileno",
    "phone",
    "email",
    "aadhaar",
    "dob",
    "account",
    "accountnumber",
    "account_no",
}


def ensure_log_dirs() -> None:
    """Ensure logs/ and logs/history/ directories exist."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)


def archive_old_logs() -> int:
    """Move previous *.log files from logs/ into logs/history/ before a new run starts."""
    ensure_log_dirs()
    moved = 0
    for item in LOGS_DIR.iterdir():
        if item.is_file() and item.suffix.lower() == ".log":
            target = HISTORY_DIR / item.name
            if target.exists():
                suffix = datetime.now().strftime("%H%M%S_%f")
                target = HISTORY_DIR / f"{item.stem}_archived_{suffix}{item.suffix}"
            try:
                shutil.move(str(item), str(target))
                moved += 1
            except OSError:
                pass
    return moved


def init_run_logging(run_prefix: str = "execution") -> Dict[str, Path]:
    """Initialize active execution and /api log paths and share them via env for xdist workers."""
    ensure_log_dirs()
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    date_str = datetime.now().strftime("%Y-%m-%d")
    exec_log = LOGS_DIR / f"{run_prefix}_{ts}.log"
    api_log = LOGS_DIR / f"api_{date_str}.log"
    exec_log.touch(exist_ok=True)
    api_log.touch(exist_ok=True)
    os.environ[_ENV_EXEC_LOG] = str(exec_log)
    os.environ[_ENV_API_LOG] = str(api_log)
    return {"execution_log": exec_log, "api_log": api_log}


def get_active_execution_log_path() -> Path:
    """Return active execution log file path (creating fallback if run started directly)."""
    ensure_log_dirs()
    env_val = os.getenv(_ENV_EXEC_LOG)
    if env_val:
        path = Path(env_val)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    return init_run_logging()["execution_log"]


def get_active_api_log_path() -> Path:
    """Return active /api network log file path."""
    ensure_log_dirs()
    env_val = os.getenv(_ENV_API_LOG)
    if env_val:
        path = Path(env_val)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
    return init_run_logging()["api_log"]


def _append_line(path: Path, line: str) -> None:
    """Thread-safe single-line append to a log file."""
    with _LOG_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line.rstrip("\n") + "\n")


def get_logger(name: str = "Framework") -> logging.Logger:
    """Return a console + active-file logger configured for clean step logging."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        formatter = logging.Formatter(
            fmt="[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
        logger.propagate = False
    return logger


def log_step(
    message: str,
    status: str = "INFO",
    tc_id: str = "RUN",
    worker_id: str = "main",
    component: str = "Runner",
) -> None:
    """Write a structured execution step record to console and active execution_<ts>.log."""
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    norm_status = status.upper()
    formatted = f"[{ts}] [{norm_status}] [worker={worker_id}] [tc_id={tc_id}] [{component}] {message}"
    _append_line(get_active_execution_log_path(), formatted)
    logger = get_logger(component)
    if norm_status in ("FAIL", "ERROR", "TIMEOUT"):
        logger.error(f"[worker={worker_id}] [{tc_id}] [{norm_status}] {message}")
    else:
        logger.info(f"[worker={worker_id}] [{tc_id}] [{norm_status}] {message}")


def log_outcome(
    tc_id: str,
    outcome: str,
    attempt: int = 1,
    duration_s: float = 0.0,
    worker_id: str = "main",
    details: str = "",
    browser: Optional[str] = None,
) -> None:
    """Record final outcome (PASS, FAIL, ERROR, TIMEOUT) with attempt, browser, and timing metadata."""
    normalized = outcome.upper()
    if normalized not in ("PASS", "FAIL", "ERROR", "TIMEOUT"):
        normalized = "ERROR"
    browser_part = f" | browser={browser}" if browser else ""
    detail_suffix = f" | {details}" if details else ""
    msg = f"OUTCOME={normalized}{browser_part} | attempt={attempt} | duration={duration_s:.2f}s{detail_suffix}"
    log_step(msg, status=normalized, tc_id=tc_id, worker_id=worker_id, component="Outcome")


def _mask_value(val: str) -> str:
    if not val:
        return "***"
    if len(val) <= 4:
        return "****"
    return f"{val[:2]}***{val[-2:]}"


def _mask_url(url: str) -> str:
    """Mask sensitive query parameter values in URLs."""
    try:
        parts = urlsplit(url)
        if not parts.query:
            return url
        masked_pairs = []
        for k, v in parse_qsl(parts.query, keep_blank_values=True):
            if k.lower() in SENSITIVE_KEYS or any(s in k.lower() for s in ("token", "otp", "pan", "secret", "pass")):
                masked_pairs.append((k, _mask_value(v)))
            else:
                masked_pairs.append((k, v))
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(masked_pairs), parts.fragment))
    except Exception:
        return url


def _mask_obj(data: Any) -> Any:
    """Recursively redact sensitive fields in parsed JSON payloads."""
    if isinstance(data, dict):
        sanitized = {}
        for k, v in data.items():
            kl = str(k).lower()
            if kl in SENSITIVE_KEYS or any(s in kl for s in ("token", "otp", "pan", "secret", "password", "auth")):
                sanitized[k] = _mask_value(str(v)) if v is not None else None
            else:
                sanitized[k] = _mask_obj(v)
        return sanitized
    if isinstance(data, list):
        return [_mask_obj(item) for item in data]
    return data


def _sanitize_payload(raw_text: Optional[str], max_len: int = 1200) -> str:
    """Mask JSON or text payloads safely and truncate to max_len."""
    if not raw_text:
        return ""
    stripped = raw_text.strip()
    if not stripped:
        return ""
    try:
        parsed = json.loads(stripped)
        masked = json.dumps(_mask_obj(parsed), ensure_ascii=False)
    except Exception:
        masked = re.sub(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", r"\1***", stripped, flags=re.IGNORECASE)
        masked = re.sub(r"\b[A-Za-z]{5}[0-9]{4}[A-Za-z]\b", "**PAN_MASKED**", masked)
    if len(masked) > max_len:
        return f"{masked[:max_len]}...(truncated)"
    return masked


def attach_api_logger(page: Page, tc_id: str, worker_id: str = "main") -> None:
    """Attach Playwright listeners that log only /api requests/responses to api_<YYYY-MM-DD>.log."""
    timings: Dict[int, float] = {}
    api_log_path = get_active_api_log_path()

    def _on_request(request: Request) -> None:
        if "/api" in request.url.lower():
            timings[id(request)] = time.perf_counter()

    def _on_response(response: Response) -> None:
        url = response.url
        if "/api" not in url.lower():
            return
        req = response.request
        started = timings.pop(id(req), None)
        elapsed_ms = (time.perf_counter() - started) * 1000.0 if started is not None else 0.0

        req_body = ""
        try:
            req_body = _sanitize_payload(req.post_data)
        except Exception:
            req_body = ""

        resp_body = ""
        try:
            ctype = (response.headers.get("content-type") or "").lower()
            if response.status not in (204, 301, 302, 304) and any(
                t in ctype for t in ("json", "text", "xml", "javascript", "x-www-form-urlencoded")
            ):
                resp_body = _sanitize_payload(response.text())
        except Exception:
            resp_body = ""

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        masked_url = _mask_url(url)
        parts = [
            f"[{ts}]",
            f"[worker={worker_id}]",
            f"[tc_id={tc_id}]",
            f"{req.method} {masked_url}",
            f"status={response.status}",
            f"time={elapsed_ms:.1f}ms",
        ]
        if req_body:
            parts.append(f"req={req_body}")
        if resp_body:
            parts.append(f"resp={resp_body}")
        _append_line(api_log_path, " | ".join(parts))

    def _on_request_failed(request: Request) -> None:
        url = request.url
        if "/api" not in url.lower():
            return
        started = timings.pop(id(request), None)
        elapsed_ms = (time.perf_counter() - started) * 1000.0 if started is not None else 0.0
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        failure_msg = request.failure or "unknown_error"
        line = (
            f"[{ts}] [worker={worker_id}] [tc_id={tc_id}] "
            f"{request.method} {_mask_url(url)} | status=FAILED ({failure_msg}) | time={elapsed_ms:.1f}ms"
        )
        _append_line(api_log_path, line)

    page.on("request", _on_request)
    page.on("response", _on_response)
    page.on("requestfailed", _on_request_failed)
