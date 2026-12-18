"""Age-based cleanup for rotated observability diagnostic logs (off hot path)."""

from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path

from .config import diagnostic_log_basenames

_ROTATED_NUMERIC_SUFFIX = re.compile(r"^(?P<base>.+\.log)\.(?P<idx>\d+)$")
_PROTECTED_SUFFIXES = (".jsonl", ".json", ".md", ".sha256", ".patch", ".ndjson")
_PROTECTED_NAME_MARKERS = (
    "execution_trace",
    "audit",
    "checkpoint",
    "recovery",
    "trade_history",
    "session_snapshot",
)
_STARTUP_DELAY_S = 0.05


def is_protected_artifact(path: Path) -> bool:
    """Non-rotating artifacts that must never be removed by diagnostic retention."""
    name = path.name.lower()
    if any(name.endswith(suf) for suf in _PROTECTED_SUFFIXES):
        return True
    return any(marker in name for marker in _PROTECTED_NAME_MARKERS)


def is_rotated_diagnostic_backup(path: Path, *, allowed_active_logs: frozenset[str]) -> bool:
    """True only for numbered RotatingFileHandler backups of known component logs."""
    if not path.is_file():
        return False
    name = path.name
    if name in allowed_active_logs:
        return False
    m = _ROTATED_NUMERIC_SUFFIX.match(name)
    if not m:
        return False
    return m.group("base") in allowed_active_logs


def cleanup_expired_rotated_diagnostic_logs(
    log_root: Path,
    *,
    max_age_days: int,
    allowed_active_logs: frozenset[str] | None = None,
    now: float | None = None,
) -> dict[str, int]:
    """
    Delete rotated diagnostic backups older than ``max_age_days``.

    Never removes active ``*.log`` files or protected artifacts (execution audit JSONL, etc.).
    """
    allowed = allowed_active_logs or diagnostic_log_basenames()
    if max_age_days <= 0 or not log_root.is_dir():
        return {"examined": 0, "deleted": 0, "skipped_protected": 0}

    t0 = now if now is not None else time.time()
    max_age_s = float(max_age_days) * 86400.0
    examined = deleted = skipped_protected = 0

    for entry in log_root.iterdir():
        if not entry.is_file():
            continue
        examined += 1
        if is_protected_artifact(entry):
            skipped_protected += 1
            continue
        if not is_rotated_diagnostic_backup(entry, allowed_active_logs=allowed):
            continue
        try:
            age = t0 - entry.stat().st_mtime
        except OSError:
            continue
        if age <= max_age_s:
            continue
        try:
            entry.unlink()
            deleted += 1
        except OSError:
            logging.getLogger("hlm.obs.global").warning(
                "observability retention failed to delete %s",
                entry,
            )

    return {"examined": examined, "deleted": deleted, "skipped_protected": skipped_protected}


class DiagnosticLogRetentionScheduler:
    """Periodic retention sweeps on a daemon thread (not on log enqueue path)."""

    def __init__(self, log_root: Path, *, max_age_days: int, interval_sec: float) -> None:
        self._log_root = log_root
        self._max_age_days = max_age_days
        self._interval_sec = max(float(interval_sec), 1.0)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.sweep_count = 0

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="hlm-obs-retention", daemon=True)
        self._thread.start()

    def stop(self, *, timeout_s: float = 2.0) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout_s)
        self._thread = None

    def _loop(self) -> None:
        time.sleep(_STARTUP_DELAY_S)
        while not self._stop.is_set():
            try:
                cleanup_expired_rotated_diagnostic_logs(self._log_root, max_age_days=self._max_age_days)
                self.sweep_count += 1
            except Exception:
                logging.getLogger("hlm.obs.global").exception("observability retention sweep failed")
            if self._stop.wait(timeout=self._interval_sec):
                break


_scheduler: DiagnosticLogRetentionScheduler | None = None
_scheduler_guard = threading.Lock()


def _stop_scheduler_unlocked() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.stop()
        _scheduler = None


def start_diagnostic_log_retention_scheduler(
    log_root: Path,
    *,
    max_age_days: int,
    enabled: bool,
    interval_sec: float,
) -> None:
    global _scheduler
    with _scheduler_guard:
        _stop_scheduler_unlocked()
        if not enabled or max_age_days <= 0:
            return
        _scheduler = DiagnosticLogRetentionScheduler(
            log_root,
            max_age_days=max_age_days,
            interval_sec=interval_sec,
        )
        _scheduler.start()


def stop_diagnostic_log_retention_scheduler() -> None:
    with _scheduler_guard:
        _stop_scheduler_unlocked()


def retention_scheduler_active() -> bool:
    with _scheduler_guard:
        sched = _scheduler
        return sched is not None and sched._thread is not None and sched._thread.is_alive()


def retention_sweep_count() -> int:
    with _scheduler_guard:
        return _scheduler.sweep_count if _scheduler is not None else 0