"""SHORT P1B Step 2 — shared initial primary TP REAL sync chain (mock executor)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_exit_phase_v1 import persist_initial_short_tp
from research_charts.hlm_live_preview_sync_v1 import persist_confirmed_initial_long_tp_to_preview_and_chart
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    plan_real_initial_long_tp_sync,
    should_skip_initial_long_tp_sync,
)
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_exit_leg_v1 import (
    reconcile_trading_stop_price,
    trading_stop_from_position_rows,
)
from research_charts.hlm_live_real_initial_tp_authorization_v1 import initial_long_tp_worker_writes_authorized
from research_charts.hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle
from research_charts.hlm_trade_coordinator_v1 import ACTION_INITIAL_LONG_TP_SYNC, evaluate_trade_coordinator
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    InitialTpTransportOM,
    _executor,
    _session,
    init_env,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-test-live"
_SETUP = "hlm-test"
_TP0 = "0.04400"
_SL_DECOY = "0.04000"


class ShortInitialTpTransportOM(InitialTpTransportOM):
    def __init__(self, *, short_sl: str = "") -> None:
        super().__init__()
        self._short_tp = ""
        self._short_sl = short_sl
        self._long_qty = "0"
        self._short_qty = "500"

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        if path.endswith("/position/trading-stop"):
            self.trading_stop_posts.append(data)
            if data.get("takeProfit"):
                if int(data.get("positionIdx") or 0) == 2:
                    self._short_tp = str(data["takeProfit"])
                else:
                    self._long_tp = str(data["takeProfit"])
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return super()._post(path, body, timeout)

    def fetch_positions(self, symbol, category="linear"):
        sym = str(symbol).upper()
        short_rows = []
        if Decimal(self._short_qty) > 0:
            short_rows.append(
                {
                    "info": {
                        "symbol": sym,
                        "positionIdx": 2,
                        "size": self._short_qty,
                        "avgPrice": "0.046",
                        "side": "Sell",
                        "takeProfit": self._short_tp,
                        "stopLoss": self._short_sl,
                    },
                    "symbol": sym,
                    "positionIdx": 2,
                    "size": self._short_qty,
                    "avgPrice": "0.046",
                    "side": "Sell",
                    "takeProfit": self._short_tp,
                    "stopLoss": self._short_sl,
                }
            )
        return short_rows


def _ledger_short():
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState

    return HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("0"),
        long_avg=None,
        short_qty=Decimal("500"),
        short_avg=Decimal("0.04600"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.1"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="led-rev-short-init",
        data_source="TEST",
        accounting_status="ok",
    )


def _preview_short() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "hedge_setup_id": _SETUP,
        "primary_side": "short",
        "strategy": {"initial_short_tp_price": _TP0, "exit_phase": "initial"},
    }


def _session_short(ledger, **extra) -> dict:
    sess = _session(ledger, **extra)
    sess["primary_side"] = "short"
    pa = dict(sess.get("position_authority") or {})
    pa["long_state"] = "CONFIRMED_FLAT"
    pa["short_state"] = "CONFIRMED_ACTIVE"
    sess["position_authority"] = pa
    snap = dict(sess.get("confirmed_position_snapshot") or {})
    snap["long_qty"] = "0"
    snap["short_qty"] = format(ledger.short_qty, "f")
    sess["confirmed_position_snapshot"] = snap
    acct = {"long_qty": "0", "short_qty": format(ledger.short_qty, "f")}
    sess["accounting"] = acct
    return sess


def _executor_short(om: ShortInitialTpTransportOM):
    ex = _executor(om)

    def _reconcile_positions(symbol: str) -> dict:
        sym = str(symbol).upper()
        return {
            "ok": True,
            "positions": {
                "symbol": sym,
                "long": [],
                "short": [
                    {
                        "symbol": sym,
                        "positionIdx": 2,
                        "size": om._short_qty,
                        "avgPrice": "0.046",
                        "takeProfit": om._short_tp,
                        "stopLoss": om._short_sl,
                    }
                ],
            },
        }

    ex.reconcile_positions = _reconcile_positions  # type: ignore[method-assign]
    return ex


def _positions_bundle(
    *,
    long_tp: str = "",
    long_sl: str = "",
    short_tp: str = "",
    short_sl: str = "",
) -> dict:
    long_row = None
    if long_tp or long_sl:
        long_row = {
            "symbol": _SYM,
            "positionIdx": 1,
            "size": "100",
            "takeProfit": long_tp,
            "stopLoss": long_sl,
        }
    short_row = None
    if short_tp or short_sl:
        short_row = {
            "symbol": _SYM,
            "positionIdx": 2,
            "size": "100",
            "takeProfit": short_tp,
            "stopLoss": short_sl,
        }
    return {
        "ok": True,
        "positions": {
            "symbol": _SYM,
            "long": [long_row] if long_row else [],
            "short": [short_row] if short_row else [],
        },
    }


def test_trading_stop_from_position_rows_leg_price_field_mapping():
    norm = normalize_reconcile_positions_bundle(
        _positions_bundle(long_tp="0.05000", long_sl="0.04800", short_tp=_TP0, short_sl=_SL_DECOY),
        symbol=_SYM,
    )
    assert trading_stop_from_position_rows(norm, leg="long_tp") == "0.05000"
    assert trading_stop_from_position_rows(norm, leg="short_tp") == _TP0
    assert trading_stop_from_position_rows(norm, leg="short_sl") == _SL_DECOY
    assert trading_stop_from_position_rows(norm, leg="long_sl") == "0.04800"


def test_short_tp_reconcile_prefers_take_profit_when_sl_also_set(init_env):
    om = ShortInitialTpTransportOM(short_sl=_SL_DECOY)
    ex = _executor_short(om)
    om._short_tp = _TP0
    px, status, _meta = reconcile_trading_stop_price(
        ex, symbol=_SYM, leg="short_tp", requested=_TP0
    )
    assert status == "exchange_confirmed"
    assert Decimal(str(px)) == Decimal(_TP0)
    assert Decimal(str(px)) != Decimal(_SL_DECOY)


def test_short_tp_reconcile_no_fabricated_confirm_without_rest_take_profit(init_env):
    om = ShortInitialTpTransportOM(short_sl=_SL_DECOY)
    ex = _executor_short(om)
    px, status, _meta = reconcile_trading_stop_price(
        ex, symbol=_SYM, leg="short_tp", requested=_TP0
    )
    assert status == "api_ack_pending_rest"
    assert Decimal(str(px)) == Decimal(_TP0)
    assert status != "exchange_confirmed"


def test_short_initial_tp_auth_plan_sync_and_preview(init_env, monkeypatch):
    persist_initial_short_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP0))
    ledger = _ledger_short()
    session = _session_short(ledger)
    preview = _preview_short()
    coord = evaluate_trade_coordinator(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    assert ACTION_INITIAL_LONG_TP_SYNC in {a["action"] for a in coord.get("allowed_actions") or []}
    auth = initial_long_tp_worker_writes_authorized(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=ledger,
        open_orders=None,
        open_orders_snapshot_ok=True,
        preview=preview,
        setup_id=_SETUP,
    )
    assert auth.get("authorized"), auth
    prep = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    assert prep.get("ok")
    assert "short_tp_price" in (prep.get("exit_levels") or {})
    om = ShortInitialTpTransportOM(short_sl=_SL_DECOY)
    ex = _executor_short(om)
    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        position_snapshot=None,
        existing_legs={},
        live_setup_id=_LIVE,
        executor=ex,
        exit_levels=prep["exit_levels"],
        sync_plan=prep["sync_plan"],
        composite_exit_revision=prep["composite_exit_revision"],
        session_doc=session,
        preview=preview,
    )
    assert out.get("actual_exchange_writes") == 1
    body = om.trading_stop_posts[0]
    assert body["positionIdx"] == 2
    assert Decimal(str(body["takeProfit"])) == Decimal(_TP0)
    leg = (out.get("legs") or {}).get("short_tp") or {}
    assert leg.get("confirmation_status") == "exchange_confirmed"
    assert Decimal(str(leg.get("exchange_confirmed_price"))) == Decimal(_TP0)
    drawing = SimpleNamespace(price=_TP0, hedge_action="initial_short_tp")
    drawings = MagicMock()
    drawings.get_drawing.return_value = drawing
    ws = SimpleNamespace(drawings=drawings)
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1.resolve_initial_short_tp_from_chart",
        lambda *a, **k: {"ok": True, "drawing_id": "d-short-tp", "price": _TP0},
    )
    monkeypatch.setattr("research_charts.hlm_live_store_v1.save_preview", lambda *a, **k: None)
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.resolve_live_preview_dir",
        lambda: "/tmp/short-p1b-step2-preview",
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda session, **k: {"ok": True},
    )
    preview_doc = {**preview, "strategy": dict(preview["strategy"])}
    proj = persist_confirmed_initial_long_tp_to_preview_and_chart(
        session_doc={**session, "exit_legs": out["legs"]},
        preview=preview_doc,
        workspace=ws,
    )
    assert proj.get("ok"), proj
    assert preview_doc["strategy"]["initial_short_tp_price"] == _TP0
    assert preview_doc["chart_line_unified"]["hedge_action"] == "initial_short_tp"


def test_short_initial_tp_chain_with_coordinator_enforcement(init_env, monkeypatch):
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    persist_initial_short_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP0))
    ledger = _ledger_short()
    session = _session_short(ledger)
    preview = _preview_short()
    prep = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    auth = initial_long_tp_worker_writes_authorized(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=ledger,
        open_orders=None,
        open_orders_snapshot_ok=True,
        preview=preview,
        setup_id=_SETUP,
    )
    assert auth.get("authorized"), auth
    om = ShortInitialTpTransportOM(short_sl=_SL_DECOY)
    ex = _executor_short(om)
    out = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        position_snapshot=None,
        existing_legs={},
        live_setup_id=_LIVE,
        executor=ex,
        exit_levels=prep["exit_levels"],
        sync_plan=prep["sync_plan"],
        composite_exit_revision=prep["composite_exit_revision"],
        session_doc=session,
        preview=preview,
    )
    leg = (out.get("legs") or {}).get("short_tp") or {}
    assert leg.get("confirmation_status") == "exchange_confirmed"
    assert Decimal(str(leg.get("exchange_confirmed_price"))) == Decimal(_TP0)


def test_short_no_duplicate_submit_when_confirmed_unchanged(init_env):
    persist_initial_short_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_TP0))
    ledger = _ledger_short()
    session = _session_short(ledger)
    preview = _preview_short()
    om = ShortInitialTpTransportOM()
    ex = _executor_short(om)
    prep = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        position_snapshot=None,
        existing_legs={},
        live_setup_id=_LIVE,
        executor=ex,
        exit_levels=prep["exit_levels"],
        sync_plan=prep["sync_plan"],
        composite_exit_revision=prep["composite_exit_revision"],
        session_doc=session,
        preview=preview,
    )
    legs2 = {
        "short_tp": {
            "confirmed_price": _TP0,
            "exchange_confirmed_price": _TP0,
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    session["exit_legs"] = legs2
    session["applied_exit_revision"] = prep["composite_exit_revision"]
    prep2 = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=legs2,
    )
    skip, _ = should_skip_initial_long_tp_sync(
        session_doc=session,
        accounting=ledger,
        exit_levels=prep2["exit_levels"],
        existing_legs=legs2,
        preview=preview,
    )
    assert prep2.get("skip_automatic_sync") or skip
    sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=ledger,
        position_snapshot=None,
        existing_legs=legs2,
        live_setup_id=_LIVE,
        executor=ex,
        exit_levels=prep2["exit_levels"],
        sync_plan=prep2["sync_plan"],
        skip_automatic_sync=prep2.get("skip_automatic_sync"),
        skip_reason=prep2.get("skip_reason"),
        composite_exit_revision=prep2.get("composite_exit_revision"),
        session_doc=session,
        preview=preview,
    )
    assert len(om.trading_stop_posts) == 1