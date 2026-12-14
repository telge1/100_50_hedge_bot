"""Age-based cleanup for rotated observability diagnostic logs (off hot path)."""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path

from .components import ComponentId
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


def schedule_diagnostic_log_retention(log_root: Path, *, max_age_days: int, enabled: bool) -> None:
    """Run retention once on a daemon thread (not on the logging enqueue path)."""
    if not enabled or max_age_days <= 0:
        return
    import threading

    def _run() -> None:
        time.sleep(0.05)
        try:
            cleanup_expired_rotated_diagnostic_logs(log_root, max_age_days=max_age_days)
        except Exception:
            logging.getLogger("hlm.obs.global").exception("observability retention sweep failed")

    threading.Thread(target=_run, name="hlm-obs-retention", daemon=True).start()