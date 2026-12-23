"""SHORT P1B Step 2 — coordinator allows INITIAL_LONG_TP_SYNC for eligible SHORT primary."""

from __future__ import annotations

from decimal import Decimal

from research_charts.hlm_exit_phase_v1 import persist_initial_short_tp
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_DYNAMIC_BE_EXIT_SYNC,
    ACTION_HEDGE_OPEN_50,
    ACTION_INITIAL_LONG_TP_SETUP_COMPLETION,
    ACTION_INITIAL_LONG_TP_SYNC,
    evaluate_trade_coordinator,
)
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    _ledger,
    _preview,
    _session,
    init_env,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-test-live"
_SETUP = "hlm-test"
_TP0 = "0.04400"


def _preview_short() -> dict:
    p = _preview()
    p["primary_side"] = "short"
    p["strategy"] = {"initial_short_tp_price": _TP0, "exit_phase": "initial"}
    return p


def _session_short(ledger, **extra) -> dict:
    sess = _session(ledger, **extra)
    sess["primary_side"] = "short"
    pa = dict(sess.get("position_authority") or {})
    pa["long_state"] = "CONFIRMED_FLAT"
    pa["short_state"] = "CONFIRMED_ACTIVE" if ledger.short_qty > 0 else "CONFIRMED_FLAT"
    sess["position_authority"] = pa
    snap = dict(sess.get("confirmed_position_snapshot") or {})
    snap["long_qty"] = format(ledger.long_qty, "f")
    snap["short_qty"] = format(ledger.short_qty, "f")
    sess["confirmed_position_snapshot"] = snap
    acct = dict(sess.get("accounting") or {})
    acct["long_qty"] = format(ledger.long_qty, "f")
    acct["short_qty"] = format(ledger.short_qty, "f")
    sess["accounting"] = acct
    return sess


def test_short_initial_tp_sync_allowed_other_short_blocks_held(init_env):
    persist_initial_short_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP0))
    ledger = _ledger(short="500", long="0")
    session = _session_short(
        ledger,
        real_session_active=True,
        hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": HEDGE_PREPARED},
    )
    preview = _preview_short()
    view = evaluate_trade_coordinator(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {row.get("action") for row in view.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed
    assert ACTION_HEDGE_OPEN_50 in allowed
    assert ACTION_DYNAMIC_BE_EXIT_SYNC not in allowed
    assert ACTION_INITIAL_LONG_TP_SETUP_COMPLETION not in allowed


def test_short_initial_tp_sync_denied_when_hedge_long_open(init_env):
    persist_initial_short_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP0))
    ledger = _ledger(short="500", long="50")
    session = _session_short(ledger, real_session_active=True)
    preview = _preview_short()
    view = evaluate_trade_coordinator(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {row.get("action") for row in view.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SYNC not in allowed


def test_long_initial_tp_sync_unchanged(init_env):
    from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp

    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal("0.07000"))
    ledger = _ledger(long="500", short="0")
    session = _session(ledger, real_session_active=True)
    preview = _preview()
    view = evaluate_trade_coordinator(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    allowed = {row.get("action") for row in view.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed