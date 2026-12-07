"""P1HFL-D — priority WS hedge dispatch + reconcile_positions normalize (fake exchange E2E)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_TRIGGER_ALREADY_CROSSED
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_hedge_overlay_v1 import build_real_hedge_open_overlay
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import load_preview
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_GEN = 17
_HEDGE_REF = "ll-654743eb16ca"
_ENTRY_OID = "dda444b0-cb80-49ed-9005-5e71bb53a0d3"


class _HedgeDispatchFakeOM(BybitOrderManager):
    """Central ops transport; positions as CCXT list (production-shaped)."""

    hlm_test_positions_double = True

    def __init__(self, *, long_qty: str = "400", positions_shape: str = "list"):
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []
        self._conditional_open: list[dict] = []
        self._long_qty = long_qty
        self._positions_shape = positions_shape

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else body
        self.posts.append((path, data))
        oid = f"hedge-oid-{len(self.posts)}"
        if path.endswith("/order/create") and data.get("triggerPrice"):
            sym = str(data.get("symbol") or "").upper()
            self._conditional_open.append(
                {
                    "symbol": sym,
                    "orderId": oid,
                    "orderLinkId": str(data.get("orderLinkId") or ""),
                    "orderStatus": "Untriggered",
                    "side": str(data.get("side") or "Sell"),
                    "positionIdx": int(data.get("positionIdx") or 2),
                    "triggerPrice": str(data.get("triggerPrice")),
                    "qty": str(data.get("qty")),
                    "leavesQty": str(data.get("qty")),
                    "triggerBy": str(data.get("triggerBy") or "LastPrice"),
                }
            )
        return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}

    def fetch_open_orders(self, symbol, category="linear"):
        sym = symbol.upper()
        return [
            {**row}
            for row in self._conditional_open
            if str(row.get("symbol") or sym).upper() == sym
        ]

    def fetch_positions(self, symbol, category="linear"):
        row = {"symbol": symbol.upper(), "positionIdx": 1, "size": self._long_qty, "side": "Buy"}
        if self._positions_shape == "list":
            return [{"info": row, **row}]
        return {"ok": True, "long": [row], "short": []}

    def fetch_positions_direct(self, symbol):
        row = {"symbol": symbol.upper(), "positionIdx": 1, "size": self._long_qty, "side": "Buy", "avgPrice": "0.05589"}
        return [{"info": row}]

    def fetch_open_orders_direct(self, symbol, order_filter="Order"):
        sym = symbol.upper()
        if str(order_filter) == "StopOrder":
            return [{"info": row, **row} for row in self._conditional_open if str(row.get("symbol") or sym).upper() == sym]
        return []

    def place_limit_order(self, payload):
        return self._post("/v5/order/create", payload.to_json())

    def place_market_order(
        self,
        *,
        symbol: str,
        side: str,
        qty: float,
        price: float | None = None,
        position_idx: int = 1,
        category: str = "linear",
        order_link_id: str | None = None,
    ):
        body = {
            "category": category,
            "symbol": symbol.upper(),
            "side": side,
            "orderType": "Market",
            "qty": f"{qty}",
            "positionIdx": position_idx,
            "timeInForce": "IOC",
        }
        if order_link_id:
            body["orderLinkId"] = order_link_id
        return self._post("/v5/order/create", json.dumps(body))

    def set_short_take_profit(self, symbol, tp_price, position_size, position_idx=2, trigger_by="LastPrice"):
        return {"retCode": 0, "retMsg": "OK", "result": {}}


@pytest.fixture
def p1hfld_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_worker_status_v1 import status_path

    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    paths["worker_status"] = status_path()
    yield paths


def _entry_link() -> str:
    return setup_order_link_id(_BASE, "live-entry", generation=_GEN)


def _pending_doc() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "entry_order_link_generation": _GEN,
        "pending_entry_session_active": True,
        "real_session_active": False,
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": _ENTRY_OID, "order_link_id": _entry_link()},
        },
    }


def _preview(*, entry_only: bool = False) -> dict:
    mode = "entry_only" if entry_only else "full_hedge"
    p = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 76,
        "strategy": {
            "planned_long_qty": "400",
            "entry_type": "Limit",
            "limit_price": "0.05589",
            "preparation_mode": mode,
            "max_hedge_pct": 50,
        },
        "action_lines": [
            {
                "live_line_ref": _HEDGE_REF,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.05567",
                "sim_drawing_id": "d-df481c16dff3",
            },
            {
                "live_line_ref": "ll-close25",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.05506",
                "sim_drawing_id": "d-29aa68f9be2e",
            },
        ],
        "order_plan": [],
    }
    rebuild_order_preparation(p, body={"readiness_variant": "B"})
    return p


def _snap(**kw) -> LiveExchangeSnapshot:
    defaults = dict(
        symbol=_SYM,
        data_source="TEST",
        variant="B",
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("400"),
        open_orders=[],
        last_price=Decimal("0.05589"),
        mark_price=Decimal("0.05589"),
    )
    defaults.update(kw)
    return LiveExchangeSnapshot(**defaults)


def _patch_exchange(monkeypatch, om: _HedgeDispatchFakeOM):
    from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot
    from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession

    ex = HlmLiveRealExecutor(order_manager=om)
    monkeypatch.setattr(
        "research_charts.hlm_canonical_order_manager_v1.load_canonical_order_manager",
        lambda **k: om,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealExecutor",
        lambda *a, **k: ex,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1.HlmLiveRealExecutor",
        lambda *a, **k: ex,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda sym, executor: WorkerOpenOrdersSnapshot(ok=True, orders=tuple(), source="test"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: _snap(),
    )
    monkeypatch.setattr(
        HlmLiveRealSession,
        "reconcile_exchange_snapshot",
        lambda self: _snap(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._wait_for_order_terminal",
        lambda *a, **k: {"ok": True, "status": "New", "order_id": "hedge-oid-1"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    return ex


def test_normalize_positions_list_and_dict_and_fail_closed():
    sym = _SYM
    list_rec = {"ok": True, "positions": [{"info": {"symbol": sym, "positionIdx": 1, "size": "400"}}]}
    norm = normalize_reconcile_positions_bundle(list_rec, symbol=sym)
    assert norm["ok"] is True
    assert norm["long_qty"] == Decimal("400")
    dict_rec = {"ok": True, "positions": {"ok": True, "long": [{"symbol": sym, "positionIdx": 1, "size": "400"}], "short": []}}
    norm2 = normalize_reconcile_positions_bundle(dict_rec, symbol=sym)
    assert norm2["long_qty"] == Decimal("400")
    bad = {"ok": True, "positions": "unexpected"}
    norm3 = normalize_reconcile_positions_bundle(bad, symbol=sym)
    assert norm3["ok"] is False
    assert norm3["reason"] == "positions_shape_unknown"


def test_priority_ws_e2e_single_hedge_create(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM(long_qty="400", positions_shape="list")
    _patch_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview(), root=p1hfld_env["preview"])

    hint = {
        "exec_id": "5007bd74-0ada-513d-8b07-e5c688e0f836",
        "exec_time": "1796395268437",
        "symbol": _SYM,
        "live_setup_id": _SID,
    }
    out = reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=p1hfld_env["real_exec"])
    pend = out.get("pending_entry_reconcile") or {}
    tick = out.get("worker_tick") or out.get("worker_tick_error") or {}
    p1hfg = (tick.get("p1hfg_hedge_tick") or {}) if isinstance(tick, dict) else {}
    assert pend.get("promoted_to_real_session") is True, pend
    flat = out.get("flat_position_reconcile") or {}
    if flat.get("skipped") == "priority_ws_confirmed_long_flat_ineligible":
        assert flat.get("deferred") is True
    assert tick, out
    hedge_posts = [b for p, b in om.posts if p == "/v5/order/create" and str(b.get("side")) == "Sell"]
    assert len(hedge_posts) == 1, (p1hfg, om.posts)
    body = hedge_posts[0]
    assert str(body.get("qty")) in ("200", "200.0")
    assert Decimal(str(body.get("triggerPrice") or "0")) == Decimal("0.05567")
    assert int((p1hfg or {}).get("actual_exchange_writes") or 0) == 1
    assert not (p1hfg or {}).get("execution_fault"), p1hfg
    events = (p1hfg or {}).get("hedge_events") or []
    assert len(events) == 1, events
    ev0 = events[0]
    assert ev0.get("ok") is True
    conf = ev0.get("confirm") or {}
    assert conf.get("conditional_confirmed") is True
    assert str(conf.get("normalized_status") or "").lower() == "untriggered"
    assert conf.get("order_id") == "hedge-oid-1"
    line_timing = ev0.get("hedge_line_timing") or {}
    marks = line_timing.get("perf_marks") or {}
    assert "position_read_end" in marks
    assert "position_read_skipped" not in marks
    assert (line_timing.get("intervals_ms") or {}).get("total_ms") is not None
    p1_timing = (p1hfg or {}).get("timing") or {}
    assert (p1_timing.get("intervals_ms") or {}).get("total_ms") is not None
    session = load_real_session(_SYM, _SID, root=p1hfld_env["real_exec"]) or {}
    hedge_map = (session.get("order_map") or {}).get(_HEDGE_REF) or {}
    assert hedge_map.get("order_id") == "hedge-oid-1"
    assert hedge_map.get("chart_kind") == "hedge_open_real"
    preview_after = load_preview(_SYM, _SID, root=p1hfld_env["preview"]) or {}
    overlay = build_real_hedge_open_overlay(
        symbol=_SYM,
        setup_id=_BASE,
        session=session,
        preview=preview_after,
    )
    assert overlay is not None
    assert (overlay.get("metadata") or {}).get("hlm_exit_kind") == "hedge_open_real"


def test_priority_ws_skips_flat_reconcile_when_order_confirmed(p1hfld_env, monkeypatch):
    from research_charts.hlm_live_flat_position_reconcile_v1 import (
        needs_flat_position_lifecycle_reconcile as needs_flat_real,
    )

    om = _HedgeDispatchFakeOM()
    _patch_exchange(monkeypatch, om)
    import research_charts.hlm_live_flat_position_reconcile_v1 as flat_mod

    monkeypatch.setattr(flat_mod, "needs_flat_position_lifecycle_reconcile", needs_flat_real)
    doc = _pending_doc()
    doc.update(
        {
            "real_session_active": True,
            "pending_entry_session_active": False,
            "entry_submit_status": "ORDER_CONFIRMED",
        }
    )
    save_real_session(doc, root=p1hfld_env["real_exec"])
    save_preview(_preview(), root=p1hfld_env["preview"])
    flat_calls: list[int] = []

    def _flat(**kw):
        flat_calls.append(1)
        return {"ok": False, "blocked": True, "reason": "position_not_flat"}

    monkeypatch.setattr(flat_mod, "reconcile_flat_position_lifecycle_session", _flat)
    hint = {
        "exec_id": "exec-flat-skip-1",
        "symbol": _SYM,
        "live_setup_id": _SID,
        "confirmed_long_qty": "400",
        "long_qty_probe": "400",
    }
    out = reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=p1hfld_env["real_exec"])
    assert out.get("reconcile_deferred") != "setup_lock_busy", out
    assert flat_calls == [], out
    loaded = load_real_session(_SYM, _SID, root=p1hfld_env["real_exec"]) or {}
    from research_charts.hlm_live_flat_position_reconcile_v1 import needs_flat_position_lifecycle_reconcile

    assert needs_flat_position_lifecycle_reconcile(loaded)
    flat = out.get("flat_position_reconcile") or {}
    assert flat.get("skipped") == "priority_ws_confirmed_long_flat_ineligible", (flat, out)


def test_priority_ws_duplicate_wake_no_second_hedge(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM()
    _patch_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview(), root=p1hfld_env["preview"])
    hint = {"exec_id": "exec-dup-1", "symbol": _SYM, "live_setup_id": _SID}
    reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=p1hfld_env["real_exec"])
    save_real_session(
        {
            **(load_real_session(_SYM, _SID, root=p1hfld_env["real_exec"]) or {}),
            "real_session_active": True,
            "pending_entry_session_active": False,
            "entry_submit_status": "ORDER_CONFIRMED",
            "order_map": {_HEDGE_REF: {"order_id": "h1", "order_link_id": "lnk1"}},
        },
        root=p1hfld_env["real_exec"],
    )
    reconcile_owned_session(_SYM, _SID, wake_hint={**hint, "exec_id": "exec-dup-2"}, exec_root=p1hfld_env["real_exec"])
    hedge_posts = [b for p, b in om.posts if p == "/v5/order/create" and str(b.get("side")) == "Sell"]
    assert len(hedge_posts) == 1


def test_p1hfg_list_position_response_no_crash(p1hfld_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: _snap(),
    )
    om = _HedgeDispatchFakeOM(positions_shape="list")
    ex = HlmLiveRealExecutor(order_manager=om)
    writes = {"n": 0}

    def _submit(**kw):
        writes["n"] += 1
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"status": "New", "order_id": "h1"}}

    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=_preview(),
        session_doc={"order_map": {}},
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=lambda live_line_ref: _submit(live_line_ref=live_line_ref),
    )
    assert writes["n"] == 1
    assert out.get("actual_exchange_writes") == 1


def test_p1hfg_invalid_positions_fail_closed_zero_writes(p1hfld_env):
    fake_exec = MagicMock()
    fake_exec.reconcile_positions.return_value = {"ok": True, "positions": object()}
    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=_preview(),
        session_doc={},
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=fake_exec,
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 1},
    )
    assert out.get("reason") == "positions_shape_unknown"
    assert out.get("actual_exchange_writes") == 0


@pytest.mark.parametrize(
    "env_overrides,long_qty,expect_writes",
    [
        ({"HLM_AUTONOMOUS_OBSERVE_ONLY": "1"}, "400", 0),
        ({"HLM_HEDGE_EXECUTION_ENABLED": "0"}, "400", 0),
        ({}, "0", 0),
    ],
)
def test_hedge_guards_block_dispatch(p1hfld_env, monkeypatch, env_overrides, long_qty, expect_writes):
    for k, v in env_overrides.items():
        monkeypatch.setenv(k, v)
    om = _HedgeDispatchFakeOM(long_qty=long_qty)
    _patch_exchange(monkeypatch, om)
    doc = _pending_doc()
    if long_qty == "0":
        doc["entry_submit_status"] = "ORDER_CONFIRMED"
    save_real_session(doc, root=p1hfld_env["real_exec"])
    preview = _preview() if "entry_only" not in env_overrides else _preview(entry_only=True)
    save_preview(preview, root=p1hfld_env["preview"])
    reconcile_owned_session(_SYM, _SID, wake_hint={"exec_id": "g1"}, exec_root=p1hfld_env["real_exec"])
    hedge_posts = [b for p, b in om.posts if p == "/v5/order/create" and str(b.get("side")) == "Sell"]
    assert len(hedge_posts) == expect_writes


def test_entry_only_preview_no_hedge(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM()
    _patch_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview(entry_only=True), root=p1hfld_env["preview"])
    reconcile_owned_session(_SYM, _SID, wake_hint={"exec_id": "eo1"}, exec_root=p1hfld_env["real_exec"])
    assert not [b for p, b in om.posts if str(b.get("side")) == "Sell"]


def test_trigger_crossed_blocks_submit(p1hfld_env, monkeypatch):
    om = _HedgeDispatchFakeOM()
    _patch_exchange(monkeypatch, om)
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: _snap(last_price=Decimal("0.05"), mark_price=Decimal("0.05")),
    )
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview(), root=p1hfld_env["preview"])
    reconcile_owned_session(_SYM, _SID, wake_hint={"exec_id": "tc1"}, exec_root=p1hfld_env["real_exec"])
    assert not [b for p, b in om.posts if str(b.get("side")) == "Sell"]


def test_partial_long_hedge_qty_halved(p1hfld_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: _snap(long_qty=Decimal("200"), planned_q0=Decimal("400")),
    )
    writes = {"n": 0}

    def _submit(**kw):
        writes["n"] += 1
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"status": "New"}}

    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=_preview(),
        session_doc={"order_map": {}},
        accounting=MagicMock(long_qty=Decimal("200"), short_qty=Decimal("0")),
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "200", "short_qty": "0"},
        submit_hedge_fn=lambda **kw: _submit(**kw),
    )
    assert out.get("actual_exchange_writes") == 1
    assert writes["n"] == 1


def test_hedge_fill_partial_tp_worker_path(p1hfld_env, monkeypatch):
    """After hedge fill accounting, p1hfg tick reaches first partial TP (same chain worker uses)."""
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: _snap(last_price=Decimal("0.05589")),
    )
    tp_calls: list[dict] = []
    session: dict = {
        "order_map": {_HEDGE_REF: {"order_id": "h1", "order_link_id": "lnk-h"}},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_FILLED", "first_tp_done": False},
    }
    acc = MagicMock(long_qty=Decimal("400"), short_qty=Decimal("200"))

    def _tp(prep, **kw):
        tp_calls.append(prep)
        return {"ok": True, "actual_exchange_writes": 1}

    out = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=_preview(),
        session_doc=session,
        accounting=acc,
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
        submit_tp_fn=_tp,
    )
    assert out.get("lifecycle", {}).get("first_tp_done") is True
    assert tp_calls


def test_execution_fault_recorded_on_p1hfg_crash(p1hfld_env, monkeypatch):
    from research_charts.hlm_worker_status_v1 import load_worker_status, worker_data_dir
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick

    iso_ud = str(p1hfld_env["ud"].resolve())
    assert str(worker_data_dir().resolve()).startswith(iso_ud)

    def _boom(**kw):
        raise RuntimeError("boom")

    monkeypatch.setattr("research_charts.hlm_hedge_execution_v1.process_p1hfg_tick", _boom)

    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.real_session_active",
        lambda sym, sid: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.load_real_session",
        lambda sym, sid: {"real_session_active": True, "entry_submit_status": "ORDER_CONFIRMED", "order_map": {}},
    )
    monkeypatch.setattr("research_charts.hlm_live_real_worker_bridge_v1.save_real_session", lambda doc: None)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: MagicMock(
            ensure_setup=lambda a, b: MagicMock(
                accounting=MagicMock(long_qty=Decimal("400"), short_qty=Decimal("0"), to_dict=lambda: {}),
                fills=[],
            ),
            ingest_ws_message=lambda m: [],
        ),
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    monkeypatch.setattr("research_charts.hlm_live_store_v1.load_preview", lambda *a, **k: _preview())
    fake_sess = MagicMock(executor=MagicMock(), submit_line_order=MagicMock())
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open", lambda *a, **k: fake_sess)
    out = process_real_worker_tick(symbol=_SYM, live_setup_id=_SID, setup_id=_SID, executor=fake_sess.executor, observe_only=False, open_orders=[])
    assert out.get("p1hfg_hedge_tick", {}).get("execution_fault") == "RuntimeError"
    st = load_worker_status()
    assert Path(p1hfld_env["worker_status"]).resolve().parent == worker_data_dir().resolve()
    setup = (st.get("setup_state") or {}).get(_SID) or {}
    assert setup.get("hlm_execution_status") == "FAULT"
    assert (setup.get("execution_fault") or {}).get("message") == "boom"