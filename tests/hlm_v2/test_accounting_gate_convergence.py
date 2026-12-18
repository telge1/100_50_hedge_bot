"""Accounting gate convergence fail-closed (Phase 5b.8a)."""

from __future__ import annotations

from types import SimpleNamespace

from hlm.accounting.gate_convergence import (
    accounting_gate_blockers,
    canonical_accounting_economics_blocked,
)
from hlm.core.trading_manager.coordinator_action_evidence import canonical_accounting_blocks_economics


def test_owned_order_deficit_requires_hook_when_worker_state_present() -> None:
    session: dict = {"trade_generation": 1}
    worker_state = SimpleNamespace(fills=[])
    blockers = accounting_gate_blockers(
        session,
        worker_state=worker_state,
        symbol="DOGEUSDT",
        accounting_deficits_for_session=None,
    )
    assert "owned_order_deficit:accounting_deficits_for_session_unavailable" in blockers


def test_owned_order_deficit_surfaces_recovery_rows() -> None:
    session: dict = {"trade_generation": 1}
    worker_state = SimpleNamespace(fills=[])

    def deficits(_session, _st, *, symbol: str) -> list[dict]:
        assert symbol == "DOGEUSDT"
        return [{"needs_recovery": True, "order_id": "oid-1"}]

    blockers = accounting_gate_blockers(
        session,
        worker_state=worker_state,
        symbol="DOGEUSDT",
        accounting_deficits_for_session=deficits,
    )
    assert blockers == ["owned_order_deficit:oid-1"]


def test_exchange_fill_pending_not_coordinator_economics_blocker() -> None:
    session = {
        "symbol": "DOGEUSDT",
        "trade_generation": 2,
        "exchange_lifecycle_confirmations": {
            "k1": {"exchange_fill_confirmed": True, "accounting_complete": False, "trade_generation": 2},
        },
    }
    blocked, reason = canonical_accounting_blocks_economics(session)
    assert blocked is False
    assert reason == ""


def test_session_projected_owned_deficit_blocks_coordinator_economics() -> None:
    session = {
        "symbol": "DOGEUSDT",
        "trade_generation": 2,
        "accounting_recovery_pending": {
            "remaining_deficits": [{"needs_recovery": True, "order_id": "ord-x"}],
        },
    }
    blocked, reason = canonical_accounting_blocks_economics(session)
    assert blocked is True
    assert reason == "owned_order_deficit:ord-x"
    assert canonical_accounting_economics_blocked(session) == (True, reason)