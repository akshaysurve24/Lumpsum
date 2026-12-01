"""Process-safe transaction reference persistence for tests/ and scripts/."""

import hashlib
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Iterator, Optional

if TYPE_CHECKING:
    from pages.success_page import SuccessPage

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TRANSACTION_FILE = PROJECT_ROOT / "data" / "generated_transaction.txt"
_THREAD_LOCK = threading.Lock()


@contextmanager
def _cross_process_lock(target_path: Path, timeout_s: float = 10.0) -> Iterator[None]:
    """Synchronize writes across threads and parallel pytest-xdist worker processes."""
    # Place lock file in system temp dir so data/ stays free of lock artifacts.
    digest = hashlib.md5(str(target_path.resolve()).encode("utf-8")).hexdigest()[:12]
    lock_path = Path(tempfile.gettempdir()) / f"tx_store_{digest}.lock"

    with _THREAD_LOCK:
        with lock_path.open("a+b") as lock_fh:
            if os.name == "nt":
                import msvcrt

                deadline = time.monotonic() + timeout_s
                while True:
                    try:
                        lock_fh.seek(0)
                        msvcrt.locking(lock_fh.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    try:
                        lock_fh.seek(0)
                        msvcrt.locking(lock_fh.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
            else:
                import fcntl

                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def save_transaction_reference(
    folio_number: str,
    transaction_no: str,
    source: str = "",
    env: str = "",
    output_path: Optional[Path] = None,
) -> Path:
    """Append a generated transaction reference mapped to its folio number in data/."""
    txn = str(transaction_no or "").strip()
    if not txn:
        raise ValueError("Cannot save empty transaction reference number.")

    folio = str(folio_number or "").strip() or "UNKNOWN"
    src = str(source or "").strip() or "unknown"
    env_name = str(env or "").strip().upper() or "UNKNOWN"
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    dest = output_path or TRANSACTION_FILE
    dest.parent.mkdir(parents=True, exist_ok=True)

    record = f"{ts} | folio={folio} | transaction_no={txn} | source={src} | env={env_name}\n"
    with _cross_process_lock(dest):
        write_header = not dest.exists() or dest.stat().st_size == 0
        with dest.open("a", encoding="utf-8") as fh:
            if write_header:
                fh.write("# timestamp | folio | transaction_no | source | env\n")
            fh.write(record)

    return dest


def record_success_transaction(
    success_page: "SuccessPage",
    folio_number: str,
    source: str = "",
    env: str = "",
    output_path: Optional[Path] = None,
) -> str:
    """Extract unique transaction number from SuccessPage and persist it against folio_number."""
    txn = success_page.extract_transaction_number()
    dest = save_transaction_reference(
        folio_number=folio_number,
        transaction_no=txn,
        source=source,
        env=env,
        output_path=output_path,
    )
    try:
        display_dest = dest.relative_to(PROJECT_ROOT)
    except ValueError:
        display_dest = dest
    success_page.log(f"Saved transaction '{txn}' against folio '{folio_number}' in {display_dest}")
    return txn
