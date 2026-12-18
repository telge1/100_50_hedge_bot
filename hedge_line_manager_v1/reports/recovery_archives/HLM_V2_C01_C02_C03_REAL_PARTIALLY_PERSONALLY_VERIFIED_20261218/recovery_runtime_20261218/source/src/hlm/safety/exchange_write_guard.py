"""Fail-closed guard against accidental live exchange writes (audit / pytest / diagnostic)."""

from __future__ import annotations

import os


class HlmExchangeWriteForbidden(RuntimeError):
    """Raised when a mutating exchange call is blocked by safety policy."""


def exchange_writes_explicitly_forbidden() -> bool:
    if os.environ.get("HLM_DIAGNOSTIC_READ_ONLY", "").strip() == "1":
        return True
    if os.environ.get("HLM_AUDIT_READ_ONLY", "").strip() == "1":
        return True
    if os.environ.get("HLM_IN_PROCESS_DIAGNOSTIC", "").strip() == "1":
        return True
    if os.environ.get("HLM_FORBID_LIVE_EXCHANGE_WRITES", "").strip() == "1":
        if os.environ.get("HLM_TEST_ALLOW_EXCHANGE_MOCK", "").strip() == "1":
            return False
        return True
    return False


def assert_hlm_exchange_write_allowed(*, operation: str) -> None:
    if exchange_writes_explicitly_forbidden():
        raise HlmExchangeWriteForbidden(
            f"exchange write blocked for {operation} (HLM_FORBID_LIVE_EXCHANGE_WRITES / diagnostic / pytest isolation)"
        )


__all__ = [
    "HlmExchangeWriteForbidden",
    "assert_hlm_exchange_write_allowed",
    "exchange_writes_explicitly_forbidden",
]