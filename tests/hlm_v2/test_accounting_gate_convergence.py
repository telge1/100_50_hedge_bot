"""Accounting gate convergence fail-closed (Phase 5b.8a)."""

from __future__ import annotations

from types import SimpleNamespace

from hlm.accounting.gate_convergence import accounting_gate_blockers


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