"""P2 — active REAL sync isolation from SIM/chart preparation rebuild."""

from __future__ import annotations

import json
import time
from copy import deepcopy
from decimal import Decimal

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload

from research_charts.hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT, HlmHedgeValidationError
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_preview_sync_v1 import rebind_preview_action_lines_from_chart
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_real_sync_isolation_v1 import active_real_sync_locked, assess_preview_sync_for_finalize
from research_charts.hlm_live_service_v1 import (
    live_get,
    live_prepare,
    live_preview_sync,
    live_start,
    live_validate,
    validate_preview_doc,
)
from research_charts.hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir, save_preview
from research_charts.hlm_live_transfer_v1 import prepare_live_preview
from research_charts.hlm_manual_sim_lab_v1 import _lab_path, sim_setup_id
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry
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
_SETUP = "hlm-p2-sync-isolation"


class _P2FakeOM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self._open: list[dict] = []
        self._nid = 7000

    def place_limit_order(self, payload: OrderPayload):
        body = json.loads(payload.to_json())
        self._nid += 1
        oid = f"p2-entry-{self._nid}"
        row = {
            "orderId": oid,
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
            "updatedTime": str(int(time.time() * 1000)),
        }
        self._open.append(row)
        return {"retCode": 0, "result": {"orderId": oid, "orderLinkId": row["orderLinkId"]}}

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


def _patch_exchange(monkeypatch, om: _P2FakeOM) -> None:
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
    monkeypatch.setattr(pf, "fetch_linear_last_price_public", lambda _s: Decimal("0.048500"))
    monkeypatch.setattr(ro, "private_read_status", lambda: {"private_read_enabled": True, "order_execution_disabled": True})
    monkeypatch.setattr(pf, "private_read_status", ro.private_read_status)


@pytest.fixture
def p2_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "p2")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    paths["sim"].joinpath("hlm_symbol_setups.json").write_text(json.dumps({_SYM: _SETUP}), encoding="utf-8")
    om = _P2FakeOM()
    _patch_exchange(monkeypatch, om)
    ws = reset_workspace_for_tests()
    return {"ws": ws, "om": om, "paths": paths}


def _live_hline(ws, action: str, price: float) -> str:
    d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action=action,
        trigger_direction="down",
        drawing_lane="live",
    )
    ws.persist_drawings()
    return d.drawing_id


def _sim_ledger_bytes() -> bytes | None:
    path = _lab_path(sim_setup_id(_SETUP, _SYM), _SYM)
    return path.read_bytes() if path.is_file() else None


def _prepare_and_start(ws) -> dict:
    live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "200",
            "entry_type": "Limit",
            "limit_price": "0.04850",
            "force_refresh": True,
            "readiness_variant": "A",
        },
    )
    live_validate({"symbol": _SYM}, session=ws)
    out = live_start(
        {
            "symbol": _SYM,
            "user_confirmed_real_start": True,
            "user_confirmed_entry_only_no_hedge": True,
        }
    )
    assert out.get("entry_submit_status") == "EXCHANGE_ACCEPTED" or out.get("ok"), out
    return out


def test_p2_prepare_before_start_validation(p2_env):
    ws = p2_env["ws"]
    _live_hline(ws, "hedge_open_50", 0.04902)
    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.048475",
            "force_refresh": True,
            "readiness_variant": "A",
        },
    )
    live_validate({"symbol": _SYM}, session=ws)
    v = validate_preview_doc(prep["preview"])
    assert v.get("valid") is True


def test_p2_start_blocked_while_pending_entry(p2_env):
    ws = p2_env["ws"]
    _prepare_and_start(ws)
    second = live_start(
        {
            "symbol": _SYM,
            "user_confirmed_real_start": True,
            "user_confirmed_entry_only_no_hedge": True,
        }
    )
    assert second.get("blocked") or second.get("ok") is False
    assert second.get("reason") or second.get("real_start_error")


def test_p2_force_refresh_prepare_blocked_during_active_real(p2_env):
    ws = p2_env["ws"]
    _prepare_and_start(ws)
    out = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "999",
            "entry_type": "Limit",
            "limit_price": "0.04800",
            "force_refresh": True,
        },
    )
    assert out.get("prepare_blocked") == "active_real_session"
    sid = live_setup_id_from_hedge(_SETUP)
    strat = load_preview(_SYM, sid, root=resolve_live_preview_dir())["strategy"]
    assert str(strat.get("planned_long_qty")) != "999"


def test_p2_sim_transfer_blocked_during_pending_entry(p2_env):
    ws = p2_env["ws"]
    _prepare_and_start(ws)
    with pytest.raises(HlmHedgeValidationError, match="real_session_active"):
        prepare_live_preview(
            ws,
            {"symbol": _SYM, "planned_long_qty": "100", "entry_type": "Market", "force_refresh": True},
            preview_root=resolve_live_preview_dir(),
        )


def test_p2_repeated_sync_preserves_entry_binding(p2_env):
    ws = p2_env["ws"]
    hedge_did = _live_hline(ws, "hedge_open_50", 0.04920)
    _prepare_and_start(ws)
    sid = live_setup_id_from_hedge(_SETUP)
    root = resolve_live_preview_dir()
    preview = load_preview(_SYM, sid, root=root)
    assert active_real_sync_locked(preview, symbol=_SYM)

    sess = load_real_session(_SYM, sid) or {}
    omap_before = deepcopy(sess.get("order_map") or {})
    lines_before = deepcopy(preview.get("action_lines") or [])

    for _ in range(3):
        live_get({"symbol": _SYM, "finalize": "light"}, session=ws)
        live_preview_sync({"symbol": _SYM}, session=ws)
        live_validate({"symbol": _SYM}, session=ws)

    preview_after = load_preview(_SYM, sid, root=root)
    sess_after = load_real_session(_SYM, sid) or {}
    assert sess_after.get("order_map") == omap_before
    entry_before = next((r for r in lines_before if r.get("hedge_action") == "hedge_open_50"), None)
    entry_after = next(
        (r for r in (preview_after.get("action_lines") or []) if r.get("hedge_action") == "hedge_open_50"),
        None,
    )
    if entry_before and entry_after:
        assert entry_after.get("sim_drawing_id") == hedge_did
        assert str(entry_after.get("trigger_price_exchange") or "") == str(
            entry_before.get("trigger_price_exchange") or ""
        )


def test_p2_hidden_bound_drawing_does_not_downgrade_to_draft(p2_env):
    ws = p2_env["ws"]
    hedge_did = _live_hline(ws, "hedge_open_50", 0.04910)
    _prepare_and_start(ws)
    sid = live_setup_id_from_hedge(_SETUP)
    root = resolve_live_preview_dir()
    preview = load_preview(_SYM, sid, root=root)
    line = next(r for r in preview["action_lines"] if r["hedge_action"] == "hedge_open_50")
    ref = str(line.get("live_line_ref") or "")
    line["exchange_order_id"] = "hedge-oid-p2"
    line["exchange_status"] = "ACTIVE"
    preview["action_lines"] = [dict(r) for r in preview["action_lines"]]
    save_preview(preview, root=root)

    sess = load_real_session(_SYM, sid) or {}
    omap = dict(sess.get("order_map") or {})
    omap[ref] = {
        "order_id": "hedge-oid-p2",
        "drawing_id": hedge_did,
        "hedge_action": "hedge_open_50",
    }
    sess["order_map"] = omap
    sess["entry_submit_status"] = "EXCHANGE_ACCEPTED"
    sess["symbol"] = _SYM
    sess["live_setup_id"] = sid
    save_real_session(sess)

    d = ws.drawings.get_drawing(hedge_did)
    ws.drawings.remove_drawing(d.drawing_id)
    ws.persist_drawings()

    changed = rebind_preview_action_lines_from_chart(ws, load_preview(_SYM, sid, root=root), symbol=_SYM)
    assert changed is False

    sync_assess = assess_preview_sync_for_finalize(ws, load_preview(_SYM, sid, root=root), symbol=_SYM)
    assert "sim_drawing_id_absent_on_chart" not in (sync_assess.get("reasons") or [])

    live_preview_sync({"symbol": _SYM}, session=ws)
    final = load_preview(_SYM, sid, root=root)
    row = next(r for r in final["action_lines"] if r["hedge_action"] == "hedge_open_50")
    assert str(row.get("exchange_order_id") or "") == "hedge-oid-p2"
    assert str(row.get("exchange_status") or "") != EXECUTION_STATUS_DRAFT


def test_p2_sim_operations_do_not_touch_real_session(p2_env):
    ws = p2_env["ws"]
    _live_hline(ws, "hedge_close_25", 0.04980)
    _prepare_and_start(ws)
    sid = live_setup_id_from_hedge(_SETUP)
    before = deepcopy(load_real_session(_SYM, sid) or {})
    root_prev = resolve_live_preview_dir()
    preview_before = deepcopy(load_preview(_SYM, sid, root=root_prev))

    sim_did = ws._trp["make_hline"](symbol=_SYM, price=0.04700, created_on_timeframe="5m")
    ws.drawings.add_drawing(sim_did)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=sim_did.drawing_id,
        hedge_action="hedge_open_50",
        trigger_direction="down",
        drawing_lane="sim",
    )
    ws.persist_drawings()
    sim_prepare_entry(ws, {"symbol": _SYM, "order_type": "Limit", "qty": "50", "limit_price": "0.04700"})
    d = ws.drawings.get_drawing(sim_did.drawing_id)
    d.price = 0.04650
    ws.drawings.update_drawing(d)
    ws.persist_drawings()

    from research_charts.hlm_manual_sim_service_v1 import sim_reset as sim_reset_service

    sim_reset_service(ws, _SYM, confirmed=True)

    after = load_real_session(_SYM, sid) or {}
    assert after.get("order_map") == before.get("order_map")
    preview_after = load_preview(_SYM, sid, root=root_prev)
    assert preview_after.get("action_lines") == preview_before.get("action_lines")


def test_p2_confirmed_entry_order_id_price_qty_stable_across_sync(p2_env):
    ws = p2_env["ws"]
    om = p2_env["om"]
    _live_hline(ws, "hedge_open_50", 0.04920)
    _prepare_and_start(ws)
    sid = live_setup_id_from_hedge(_SETUP)
    sess0 = load_real_session(_SYM, sid) or {}
    from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

    entry_map = dict(sess0.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    oid_before = str(entry_map.get("order_id") or "").strip()
    assert oid_before
    open0 = om.fetch_open_orders(_SYM)
    assert len(open0) == 1
    price_before = str(open0[0].get("price") or "")
    qty_before = str(open0[0].get("qty") or "")

    for _ in range(3):
        live_get({"symbol": _SYM, "finalize": "light"}, session=ws)
        live_preview_sync({"symbol": _SYM}, session=ws)

    sess1 = load_real_session(_SYM, sid) or {}
    entry_after = dict(sess1.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    assert str(entry_after.get("order_id") or "") == oid_before
    open1 = om.fetch_open_orders(_SYM)
    assert len(open1) == 1
    assert str(open1[0].get("price") or "") == price_before
    assert str(open1[0].get("qty") or "") == qty_before


def test_p2_planned_hedge_line_drag_edits_preview_without_extra_exchange_orders(p2_env, monkeypatch):
    from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.fetch_live_price_snapshot",
        lambda _sym: LivePriceSnapshot(
            symbol=_SYM,
            last_price=Decimal("0.050000"),
            mark_price=Decimal("0.050000"),
            source="p2-test",
            fetched_at=time.time(),
        ),
    )

    ws = p2_env["ws"]
    om = p2_env["om"]
    hedge_did = _live_hline(ws, "hedge_open_50", 0.04915)
    _prepare_and_start(ws)
    assert len(om.fetch_open_orders(_SYM)) == 1
    sid = live_setup_id_from_hedge(_SETUP)
    root = resolve_live_preview_dir()
    preview = load_preview(_SYM, sid, root=root)
    new_px = "0.04925"
    out = preview_drag_update_price(
        ws,
        preview,
        {"symbol": _SYM, "sim_drawing_id": hedge_did, "trigger_price": new_px},
        preview_root=root,
    )
    assert out.get("ok") is True
    assert len(om.fetch_open_orders(_SYM)) == 1
    preview2 = load_preview(_SYM, sid, root=resolve_live_preview_dir())
    row = next(r for r in preview2["action_lines"] if r["hedge_action"] == "hedge_open_50")
    assert str(row.get("trigger_price_exchange") or "").startswith("0.04925")


def test_p2_real_sync_leaves_sim_ledger_unchanged(p2_env):
    ws = p2_env["ws"]
    sim_prepare_entry(ws, {"symbol": _SYM, "order_type": "Limit", "qty": "500", "limit_price": "0.04711"})
    ledger_before = _sim_ledger_bytes()
    assert ledger_before is not None
    _prepare_and_start(ws)
    for _ in range(4):
        live_get({"symbol": _SYM, "finalize": "light"}, session=ws)
        live_preview_sync({"symbol": _SYM}, session=ws)
    assert _sim_ledger_bytes() == ledger_before