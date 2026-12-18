"""Dashboard-process observability bootstrap (fail-soft, one stack per PID)."""

from __future__ import annotations

import logging

_logger = logging.getLogger(__name__)


def ensure_dashboard_observability_configured() -> bool:
    """Configure structured HLM logging once per process; never raises to callers."""
    try:
        from hlm.observability import configure_observability, is_configured

        if is_configured():
            return True
        configure_observability()
        return True
    except Exception:
        _logger.warning("HLM observability bootstrap failed", exc_info=True)
        return False


def shutdown_dashboard_observability() -> None:
    """Flush queues and release listeners; safe if never configured."""
    try:
        from hlm.observability import shutdown_observability

        shutdown_observability()
    except Exception:
        _logger.warning("HLM observability shutdown failed", exc_info=True)