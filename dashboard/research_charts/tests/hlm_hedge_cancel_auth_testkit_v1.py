"""Shared P2C cancel authorization fixtures for productive-path tests."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from research_charts.hlm_hedge_cancel_authorization_v1 import evaluate_opening_hedge_cancel_authorization
from research_charts.hlm_hedge_open_cancel_v1 import plan_open_hedge_cancels
import time

from research_charts.hlm_long_exit_evidence_v1 import record_ws_long_entry_fill, record_ws_long_exit_fill
from research_charts.hlm_position_authority_v1 import ingest_rest_reconcile


def with_positions_read_for_tests(reconcile: dict[str, Any]) -> dict[str, Any]:
    if reconcile.get("positions_read"):
        return reconcile
    obs = float(time.time())
    return {
        **reconcile,
        "positions_read": {"ok": True, "transport_status": "success", "observation_timestamp": obs},
    }


def seed_full_long_exit_evidence(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str,
    long_qty_before: str | Decimal = "500",
    exec_id: str = "test-long-exit-exec",
) -> dict[str, Any]:
    ref = Decimal(str(long_qty_before))
    record_ws_long_entry_fill(
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        exec_id=f"{exec_id}-entry",
        entry_qty=ref,
        observation_timestamp=time.time() - 10.0,
    )
    return record_ws_long_exit_fill(
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        exec_id=exec_id,
        exit_qty=ref,
        long_qty_before=ref,
        observation_timestamp=time.time() - 5.0,
    )


def build_open_hedge_cancel_authorization(
    *,
    symbol: str,
    setup_id: str,
    live_setup_id: str,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    open_orders: list[dict[str, Any]] | None,
    reconcile: dict[str, Any],
    executor: Any | None = None,
    source_path: str = "testkit",
) -> dict[str, Any] | None:
    sym = symbol.upper()
    gen = session_doc.get("trade_generation")
    reconcile = with_positions_read_for_tests(reconcile)
    bundle = ingest_rest_reconcile(
        symbol=sym,
        live_setup_id=live_setup_id,
        trade_generation=gen,
        reconcile=reconcile,
    )
    session_doc["position_authority"] = bundle
    plan = plan_open_hedge_cancels(
        session_doc=session_doc,
        open_orders=open_orders,
        setup_id=setup_id,
        preview=preview,
        open_orders_snapshot_ok=open_orders is not None,
    )
    ev = evaluate_opening_hedge_cancel_authorization(
        source_path=source_path,
        symbol=sym,
        live_setup_id=live_setup_id,
        session_doc=session_doc,
        position_authority=bundle,
        cancel_plan=plan,
        executor=executor,
    )
    return ev.get("authorization") if ev.get("allowed") else None