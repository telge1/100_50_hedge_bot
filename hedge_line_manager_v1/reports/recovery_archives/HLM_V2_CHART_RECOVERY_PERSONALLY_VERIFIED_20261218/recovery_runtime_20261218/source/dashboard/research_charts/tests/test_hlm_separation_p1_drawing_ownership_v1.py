"""P1 — SIM vs REAL drawing lane ownership (isolated)."""

from __future__ import annotations

import json
from copy import deepcopy
from decimal import Decimal

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload

from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, list_hedge_lines
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_preview_sync_v1 import rebind_preview_action_lines_from_chart
from research_charts.hlm_live_real_store_v1 import load_real_session
from research_charts.hlm_live_service_v1 import live_prepare, live_start, live_validate
from research_charts.hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir
from research_charts.hlm_live_transfer_v1 import collect_sim_hlines
from research_charts.hlm_manual_sim_lab_v1 import _lab_path, load_bundle, sim_setup_id
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry
from research_charts.hlm_setup_lane_v1 import live_chart_setup_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}
_SYM = "DOGEUSDT"
_REG = "hlm-p1-drawing-lane"


class _P1FakeOM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self._open: list[dict] = []

    def place_limit_order(self, payload: OrderPayload):
        body = json.loads(payload.to_json())
        row = {
            "orderId": "p1-entry",
            "orderLinkId": str(body.get("orderLinkId") or ""),
            "orderStatus": "New",
            "side": "Buy",
            "orderType": "Limit",
            "positionIdx": 1,
            "price": str(body.get("price") or ""),
            "qty": str(body.get("qty") or ""),
            "leavesQty": str(body.get("qty") or ""),
            "cumExecQty": "0",
            "symbol": _SYM,
        }
        self._open.append(row)
        return {"retCode": 0, "result": {"orderId": "p1-entry"}}

    def fetch_open_orders(self, symbol, category="linear"):
        return [dict(r) for r in self._open]

    def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
        return [{"info": dict(r)} for r in self.fetch_open_orders(symbol)]

    def fetch_order_history(self, *a, **k):
        return []

    def fetch_positions(self, *a, **k):
        return []

    def fetch_positions_direct(self, *a, **k):
        return []


def _patch_exchange(monkeypatch, om: _P1FakeOM) -> None:
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_canonical_order_manager_v1 as cam
    import research_charts.hlm_live_preflight_v1 as pf

    loader = lambda **kwargs: om  # noqa: E731
    monkeypatch.setattr(ro, "_load_order_manager", lambda: om)
    monkeypatch.setattr(cam, "load_canonical_order_manager", loader)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.load_canonical_order_manager", loader)
    monkeypatch.setattr(
        ro,
        "fetch_open_orders",
        lambda sym: {
            "ok": True,
            "symbol": sym,
            "orders": [
                {
                    "orderId": r["orderId"],
                    "orderLinkId": r.get("orderLinkId"),
                    "symbol": sym,
                    "orderStatus": "New",
                    "price": r.get("price"),
                    "qty": r.get("qty"),
                    "leavesQty": r.get("leavesQty"),
                    "cumExecQty": "0",
                }
                for r in om.fetch_open_orders(sym)
            ],
        },
    )
    monkeypatch.setattr(ro, "fetch_positions", lambda symbol: {"ok": True, "long": [], "short": []})
    monkeypatch.setattr(
        ro,
        "fetch_wallet_balance",
        lambda account_type="UNIFIED": {
            "ok": True,
            "result": {"list": [{"coin": [{"coin": "USDT", "availableBalance": "100000"}]}]},
        },
    )
    monkeypatch.setattr(pf, "fetch_wallet_balance", ro.fetch_wallet_balance)
    monkeypatch.setattr(pf, "fetch_linear_last_price_public", lambda _s: Decimal("0.04900"))


@pytest.fixture
def p1_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "p1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    paths["sim"].joinpath("hlm_symbol_setups.json").write_text(json.dumps({_SYM: _REG}), encoding="utf-8")

    import research_charts.hlm_live_finalize_v1 as fin_mod

    def _fin(session, preview, body, mode, **kwargs):
        if preview is not None:
            preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        return {"ok": True}

    monkeypatch.setattr(fin_mod, "finalize_preview_from_session", _fin)
    om = _P1FakeOM()
    _patch_exchange(monkeypatch, om)
    ws = reset_workspace_for_tests()
    return {"ws": ws, "om": om, "paths": paths}


def _sim_hline(ws, action: str, price: float) -> str:
    d = ws._trp["make_hline"](symbol=_SYM, price=price, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction="down", drawing_lane="sim")
    ws.persist_drawings()
    return d.drawing_id


def _live_hline(ws, action: str, price: float) -> str:
    d = ws._trp["make_hline"](symbol=_SYM, price=price, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction="down", drawing_lane="live")
    ws.persist_drawings()
    return d.drawing_id


def test_lane_collect_isolated(p1_env):
    ws = p1_env["ws"]
    sim_id = _sim_hline(ws, "hedge_open_50", 0.04800)
    live_id = _live_hline(ws, "hedge_open_50", 0.04950)
    live_sid = live_chart_setup_id(_REG)
    sim_rows = collect_sim_hlines(ws, _SYM, active_setup_id=_REG)
    live_rows = collect_sim_hlines(ws, _SYM, active_setup_id=live_sid)
    assert {r["sim_drawing_id"] for r in sim_rows} == {sim_id}
    assert {r["sim_drawing_id"] for r in live_rows} == {live_id}
    assert len(list_hedge_lines(ws, symbol=_SYM)) == 1


def test_real_prepare_ignores_sim_pending_entry_limit(p1_env):
    ws = p1_env["ws"]
    sim_prepare_entry(
        ws,
        {"symbol": _SYM, "order_type": "Limit", "qty": "500", "limit_price": "0.04711"},
    )
    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "200",
            "entry_type": "Limit",
            "limit_price": "0.04999",
            "force_refresh": True,
        },
    )
    strat = prep["preview"]["strategy"]
    assert strat["limit_price"] == "0.04999"
    assert strat.get("limit_price_source") == "real_operator"


def test_real_prepare_binds_live_lane_prices_only(p1_env):
    ws = p1_env["ws"]
    _sim_hline(ws, "hedge_open_50", 0.04810)
    live_tp = _live_hline(ws, "hedge_open_50", 0.04920)
    prep = live_prepare(
        ws,
        {"symbol": _SYM, "planned_long_qty": "300", "entry_type": "Market", "force_refresh": True},
    )
    ids = {row["sim_drawing_id"] for row in prep["preview"]["action_lines"]}
    assert ids == {live_tp}
    rows = prep["preview"]["action_lines"]
    assert Decimal(str(rows[0]["trigger_price_exchange"])) == Decimal("0.04920")


def test_move_sim_drawing_does_not_change_real_preview(p1_env):
    ws = p1_env["ws"]
    sim_did = _sim_hline(ws, "hedge_open_50", 0.04800)
    _live_hline(ws, "hedge_open_50", 0.04900)
    live_prepare(
        ws,
        {"symbol": _SYM, "planned_long_qty": "100", "entry_type": "Limit", "limit_price": "0.04950", "force_refresh": True},
    )
    sid = live_setup_id_from_hedge(_REG)
    before = deepcopy(load_preview(_SYM, sid, root=resolve_live_preview_dir()))
    d = ws.drawings.get_drawing(sim_did)
    d.price = 0.04777
    ws.drawings.update_drawing(d)
    ws.persist_drawings()
    rebind_preview_action_lines_from_chart(ws, before, symbol=_SYM)
    after = load_preview(_SYM, sid, root=resolve_live_preview_dir())
    assert after["action_lines"] == before["action_lines"]


def test_live_preview_prepared_green_overlay_without_sim(p1_env):
    ws = p1_env["ws"]
    live_prepare(
        ws,
        {"symbol": _SYM, "planned_long_qty": "150", "entry_type": "Limit", "limit_price": "0.04940", "force_refresh": True},
    )
    ovs = append_hlm_exit_overlays([], _SYM, ws)
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in ovs}
    assert "long_limit_prepared_real" in kinds
    assert "long_limit_prepared" not in kinds


def test_sim_reset_preserves_real_drawings_and_session(p1_env):
    ws = p1_env["ws"]
    live_did = _live_hline(ws, "hedge_close_25", 0.04980)
    live_prepare(
        ws,
        {"symbol": _SYM, "planned_long_qty": "100", "entry_type": "Limit", "limit_price": "0.04950", "force_refresh": True},
    )
    live_validate({"symbol": _SYM}, session=ws)
    live_start(
        {
            "symbol": _SYM,
            "user_confirmed_real_start": True,
            "user_confirmed_entry_only_no_hedge": True,
        }
    )
    sid = live_setup_id_from_hedge(_REG)
    sess_before = load_real_session(_SYM, sid) or {}
    sim_prepare_entry(ws, {"symbol": _SYM, "order_type": "Limit", "qty": "50", "limit_price": "0.04700"})
    from research_charts.hlm_manual_sim_service_v1 import sim_reset as sim_reset_service

    sim_reset_service(ws, _SYM, confirmed=True)
    assert ws.drawings.get_drawing(live_did) is not None
    sess_after = load_real_session(_SYM, sid) or {}
    assert sess_after.get("order_map") == sess_before.get("order_map")


def test_real_prepare_does_not_delete_sim_ledger(p1_env):
    ws = p1_env["ws"]
    sim_prepare_entry(ws, {"symbol": _SYM, "order_type": "Limit", "qty": "80", "limit_price": "0.04650"})
    sid_sim = sim_setup_id(_REG, _SYM)
    ledger = _lab_path(sid_sim, _SYM)
    assert ledger.is_file()
    before_bytes = ledger.read_bytes()
    _live_hline(ws, "hedge_open_50", 0.04910)
    live_prepare(
        ws,
        {"symbol": _SYM, "planned_long_qty": "90", "entry_type": "Limit", "limit_price": "0.04915", "force_refresh": True},
    )
    assert ledger.read_bytes() == before_bytes
    bundle = load_bundle(symbol=_SYM, hedge_setup_id=_REG)
    assert bundle is not None
    assert bundle.pending_entry is not None


def test_sim_purge_does_not_remove_live_lane_drawings(p1_env):
    ws = p1_env["ws"]
    sim_did = _sim_hline(ws, "hedge_open_50", 0.04820)
    live_did = _live_hline(ws, "hedge_open_50", 0.04930)
    from research_charts.hlm_hedge_service_v1 import purge_sim_hedge_hlines_for_reset

    out = purge_sim_hedge_hlines_for_reset(ws, symbol=_SYM, hedge_setup_id=_REG)
    assert sim_did in (out.get("removed_drawing_ids") or [])
    assert ws.drawings.get_drawing(live_did) is not None