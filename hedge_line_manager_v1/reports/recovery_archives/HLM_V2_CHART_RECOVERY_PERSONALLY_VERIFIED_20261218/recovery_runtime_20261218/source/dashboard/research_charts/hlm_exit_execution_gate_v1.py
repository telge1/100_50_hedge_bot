"""HLM exit — hard block on exchange writes (E-phase)."""

from __future__ import annotations

import os


class HlmExitWriteForbidden(RuntimeError):
    pass


def assert_exit_exchange_writes_forbidden() -> None:
    if os.environ.get("HLM_EXIT_LIVE_ARMED", "").strip() == "1":
        raise HlmExitWriteForbidden("HLM_EXIT_LIVE_ARMED is forbidden without explicit user live test")
    if os.environ.get("HLM_WORKER_ALLOW_ORDER_WRITES", "").strip() == "1":
        raise HlmExitWriteForbidden("order writes forbidden")


def gate_blocked_payload(action: str, *, body: dict) -> dict:
    assert_exit_exchange_writes_forbidden()
    return {
        "ok": False,
        "blocked": True,
        "action": action,
        "endpoint": "POST /v5/position/trading-stop",
        "prepare_body": body,
        "note": "REST ACK alone is not confirmation; WS/order reconcile required for live.",
        "exchange_verification": "EXCHANGE_VERIFICATION_PENDING",
    }