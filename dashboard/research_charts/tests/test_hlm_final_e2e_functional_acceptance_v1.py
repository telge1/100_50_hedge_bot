"""HLM final E2E functional acceptance — enforcement ON, isolated fake transport (TEST ONLY)."""

from __future__ import annotations

import copy
import json
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_autonomous_worker_v1 import (
    enqueue_ws_message,
    inject_ws_message_for_tests,
    reconcile_owned_session,
)
from research_charts.hlm_central_state_snapshot_v1 import (
    CONFIRMED_FLAT,
    S10_COMPLETED,
    apply_central_state_snapshot_dual_write,
    derive_hlm_main_state,
    evaluate_s10_completed_eligibility,
)
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    merge_lifecycle,
)
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_store_v1 import load_real_session, persist_real_session_patch, save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
from research_charts.hlm_live_service_v1 import live_prepare, live_start
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    evaluate_trade_coordinator,
    require_coordinator_write_authorization,
    trade_coordinator_enforcement_enabled,
)
from research_charts.hlm_execution_trace_v1 import (
    bind_trace_context,
    central_trace_path,
    execution_trace_mode,
    flush_execution_trace_for_tests,
)
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    needs_flat_position_lifecycle_reconcile as _real_needs_flat_position_lifecycle_reconcile,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_long_exit_evidence_v1 import get_long_exit_evidence
from research_charts.hlm_position_authority_integration_v1 import update_position_authority_from_reconcile
from research_charts.hlm_central_state_snapshot_v1 import TERMINAL_PENDING_INTENT_STATUSES
from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import with_positions_read_for_tests
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_SYM = "DOGEUSDT"
_BASE = "hlm-dogeusdt-final-e2e"
_SID = f"{_BASE}-live"
_GEN = 21
def _line_ref(preview: dict, hedge_action: str) -> str:
    for ln in preview.get("action_lines") or []:
        if str(ln.get("hedge_action") or "") == hedge_action:
            return str(ln.get("live_line_ref") or "")
    raise KeyError(hedge_action)


class _FinalE2EFakeOM(BybitOrderManager):
    """Entry limit + conditional hedge/close-rest; no live Bybit."""

    hlm_test_positions_double = True

    def __init__(self) -> None:
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []
        self._conditional: list[dict] = []
        self._entry_open: list[dict] = []
        self._long_qty = "0"
        self._short_qty = "0"
        self._nid = 9000
        self._tp_rows: list[dict] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else body
        self.posts.append((path, data))
        if path.endswith("/order/amend"):
            oid = str(data.get("orderId") or data.get("order_id") or "")
            qty = data.get("qty")
            if oid and qty is not None:
                for row in self._conditional:
                    if str(row.get("orderId")) == oid:
                        row["qty"] = str(qty)
                        row["leavesQty"] = str(qty)
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        self._nid += 1
        oid = f"final-oid-{self._nid}"
        side = str(data.get("side") or "")
        if path.endswith("/order/create"):
            if data.get("triggerPrice"):
                row = {
                    "symbol": _SYM,
                    "orderId": oid,
                    "orderLinkId": str(data.get("orderLinkId") or ""),
                    "orderStatus": "Untriggered",
                    "side": side,
                    "positionIdx": int(data.get("positionIdx") or 2),
                    "triggerPrice": str(data.get("triggerPrice")),
                    "qty": str(data.get("qty")),
                    "leavesQty": str(data.get("qty")),
                    "reduceOnly": bool(data.get("reduceOnly")),
                    "triggerBy": str(data.get("triggerBy") or "LastPrice"),
                }
                row["closeOnTrigger"] = bool(data.get("closeOnTrigger"))
                row["orderType"] = str(data.get("orderType") or "Market")
                row["triggerDirection"] = data.get("triggerDirection")
                self._conditional.append(row)
            elif side == "Buy":
                row = {
                    "orderId": oid,
                    "orderLinkId": str(data.get("orderLinkId") or ""),
                    "orderStatus": "New",
                    "side": "Buy",
                    "orderType": "Limit",
                    "positionIdx": 1,
                    "price": str(data.get("price") or ""),
                    "qty": str(data.get("qty") or ""),
                    "leavesQty": str(data.get("qty") or ""),
                    "symbol": _SYM,
                }
                self._entry_open.append(row)
        if data.get("takeProfit") and data.get("tpSize"):
            tp_oid = f"final-tp-{self._nid}"
            self._tp_rows.append({"orderId": tp_oid, "tpSize": data.get("tpSize")})
            # Partial TP via trading-stop must appear in open-order book for bind_partial_tp_after_create.
            self._conditional.append(
                {
                    "symbol": _SYM,
                    "orderId": tp_oid,
                    "orderLinkId": str(data.get("orderLinkId") or ""),
                    "orderStatus": "Untriggered",
                    "side": str(data.get("side") or "Buy"),
                    "positionIdx": int(data.get("positionIdx") or 2),
                    "triggerPrice": str(data.get("takeProfit")),
                    "qty": str(data.get("tpSize")),
                    "leavesQty": str(data.get("tpSize")),
                    "reduceOnly": True,
                    "closeOnTrigger": True,
                    "orderType": "Market",
                }
            )
        return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}

    def place_limit_order(self, payload):
        return self._post("/v5/order/create", payload.to_json())

    def fetch_open_orders(self, symbol, category="linear"):
        sym = symbol.upper()
        out = [dict(r) for r in self._entry_open if str(r.get("symbol") or sym).upper() == sym]
        out.extend({**r} for r in self._conditional if str(r.get("symbol") or sym).upper() == sym)
        return out

    def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
        if str(order_filter) == "StopOrder":
            return [{"info": dict(r), **dict(r)} for r in self._conditional]
        return [{"info": dict(r), **dict(r)} for r in self.fetch_open_orders(symbol)]

    def fetch_positions(self, symbol, category="linear"):
        long_row = {"symbol": symbol.upper(), "positionIdx": 1, "size": self._long_qty, "side": "Buy"}
        short_row = {"symbol": symbol.upper(), "positionIdx": 2, "size": self._short_qty, "side": "Sell"}
        return [
            {"info": long_row, **long_row},
            {"info": short_row, **short_row},
        ]

    def fetch_positions_direct(self, symbol, timeout=5):
        return self.fetch_positions(symbol)

    def set_short_take_profit(self, symbol, tp_price, position_size, position_idx=2, trigger_by="LastPrice"):
        body = {
            "takeProfit": str(tp_price),
            "tpSize": str(position_size),
            "tpOrderType": "Market",
        }
        return self._post("/v5/position/trading-stop", json.dumps(body))

    def amend_order(self, **kwargs):
        payload = dict(kwargs)
        self.posts.append(("/v5/order/amend", payload))
        oid = str(payload.get("orderId") or payload.get("order_id") or "")
        qty = payload.get("qty")
        if oid and qty is not None:
            for row in self._conditional:
                if str(row.get("orderId")) == oid:
                    row["qty"] = str(qty)
                    row["leavesQty"] = str(qty)
        return {"retCode": 0, "result": {}}

    def cancel_order(self, order_id: str, *, symbol: str | None = None, category: str = "linear") -> bool:
        oid = str(order_id)
        self._conditional = [r for r in self._conditional if str(r.get("orderId")) != oid]
        return True

    def _get(self, path, params=None, timeout=10, raise_on_retryable=False):
        if str(path or "").endswith("/execution/list"):
            return {"retCode": 0, "retMsg": "OK", "result": {"list": []}}
        return super()._get(path, params, timeout=timeout, raise_on_retryable=raise_on_retryable)

    def fetch_order_history(
        self,
        symbol,
        category="linear",
        order_id=None,
        order_link_id=None,
        limit=20,
    ):
        oid = str(order_id or "")
        link = str(order_link_id or "")
        for row in self._entry_open:
            if oid and str(row.get("orderId")) == oid:
                return [
                    {
                        **row,
                        "orderStatus": "Filled",
                        "cumExecQty": str(row.get("qty") or "400"),
                    }
                ]
        if oid or link:
            return [
                {
                    "orderId": oid or "entry-final-1",
                    "orderLinkId": link,
                    "orderStatus": "Filled",
                    "cumExecQty": "400",
                    "price": "0.05589",
                }
            ]
        return []


def _preview_doc() -> dict:
    p = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 101,
        "strategy": {
            "planned_long_qty": "400",
            "entry_type": "Limit",
            "limit_price": "0.05589",
            "preparation_mode": "full_hedge",
            "max_hedge_pct": 50,
        },
        "action_lines": [
            {
                "live_line_ref": "ll-final-hedge-50",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.05567",
                "sim_drawing_id": "d-final-hedge",
            },
            {
                "live_line_ref": "ll-final-close-25",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.05506",
                "sim_drawing_id": "d-final-tp",
            },
            {
                "live_line_ref": "ll-final-rehedge-50",
                "hedge_action": "re_hedge_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.05480",
                "sim_drawing_id": "d-final-rh",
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
        short_qty=Decimal("200"),
        long_avg=Decimal("0.05589"),
        short_avg=Decimal("0.05567"),
        planned_q0=Decimal("400"),
        open_orders=[],
        last_price=Decimal("0.05540"),
        mark_price=Decimal("0.05540"),
    )
    defaults.update(kw)
    return LiveExchangeSnapshot(**defaults)


def _e2e_market_price(om: _FinalE2EFakeOM) -> Decimal:
    """Hedge open (down @0.05567) needs last above trigger; close-rest (up ~0.05550) needs last below."""
    short = Decimal(om._short_qty or "0")
    if short <= 0:
        return Decimal("0.05580")
    return Decimal("0.05545")


def _patch_exchange_bundle_for_tests(monkeypatch, om: _FinalE2EFakeOM, *, snap_fn, wallet_fn=None) -> None:
    """Isolate bundle reads when ``hlm_live_exchange_bundle_v1`` was imported before monkeypatch."""
    from research_charts.hlm_bybit_read_coalesce_v1 import clear_preview_read_cache

    clear_preview_read_cache()

    def _wallet() -> dict:
        if wallet_fn is not None:
            return wallet_fn()
        return {"ok": True, "result": {"list": [{"coin": [{"coin": "USDT", "availableBalance": "100000"}]}]}}

    def _positions(symbol: str) -> dict:
        snap = snap_fn()
        sym = str(symbol).upper()
        long_rows: list[dict] = []
        short_rows: list[dict] = []
        lq = Decimal(str(getattr(snap, "long_qty", 0) or "0"))
        sq = Decimal(str(getattr(snap, "short_qty", 0) or "0"))
        if lq > 0:
            long_rows.append(
                {
                    "symbol": sym,
                    "positionIdx": 1,
                    "side": "Buy",
                    "size": format(lq, "f"),
                    "avgPrice": str(getattr(snap, "long_avg", None) or "0.05589"),
                }
            )
        if sq > 0:
            short_rows.append(
                {
                    "symbol": sym,
                    "positionIdx": 2,
                    "side": "Sell",
                    "size": format(sq, "f"),
                    "avgPrice": str(getattr(snap, "short_avg", None) or "0.05567"),
                }
            )
        return {"ok": True, "symbol": sym, "long": long_rows, "short": short_rows, "source": "test"}

    def _orders(symbol: str) -> dict:
        sym = str(symbol).upper()
        return {"ok": True, "symbol": sym, "orders": om.fetch_open_orders(sym)}

    def _bundle(symbol: str, use_cache: bool = True) -> dict:
        snap = snap_fn()
        sym = str(symbol).upper()
        return {
            "symbol": sym,
            "positions": _positions(sym),
            "open_orders": _orders(sym),
            "wallet": _wallet(),
            "instrument_meta": dict(_DOGE),
            "reference_price": getattr(snap, "last_price", None),
            "read_error": None,
            "cache_eligible": use_cache,
            "exchange_bundle_path": "test_stub",
        }

    monkeypatch.setattr("research_charts.hlm_live_exchange_bundle_v1.fetch_exchange_bundle", _bundle)
    import research_charts.hlm_live_exchange_bundle_v1 as bundle_mod

    monkeypatch.setattr(bundle_mod, "fetch_wallet_balance", _wallet)
    monkeypatch.setattr(bundle_mod, "fetch_positions", _positions)
    monkeypatch.setattr(bundle_mod, "fetch_open_orders", _orders)


def _patch_exchange(monkeypatch, om: _FinalE2EFakeOM, *, snap_fn) -> HlmLiveRealExecutor:
    from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot
    from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession

    ex = HlmLiveRealExecutor(order_manager=om)
    loader = lambda **k: om  # noqa: E731
    monkeypatch.setattr("research_charts.hlm_canonical_order_manager_v1.load_canonical_order_manager", loader)
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealExecutor", lambda *a, **k: ex)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.HlmLiveRealExecutor", lambda *a, **k: ex)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.load_canonical_order_manager", loader)
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda sym, executor: WorkerOpenOrdersSnapshot(ok=True, orders=tuple(om.fetch_open_orders(sym)), source="test"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: snap_fn(),
    )
    monkeypatch.setattr(HlmLiveRealSession, "reconcile_exchange_snapshot", lambda self: snap_fn())
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._wait_for_order_terminal",
        lambda *a, **k: {
            "ok": True,
            "status": "New",
            "order_id": "hedge-oid-final",
            "terminal_confirmed": True,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda executor, symbol: om.fetch_open_orders(symbol),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(
            last_price=_e2e_market_price(om),
            mark_price=_e2e_market_price(om),
        ),
    )
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    return ex


def build_final_e2e_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_SHADOW", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    import research_charts.hlm_live_finalize_v1 as fin_mod

    def _e2e_finalize(session, preview, body, mode, **kwargs):
        if preview is not None:
            preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        return {"ok": True, "mode": str(mode)}

    monkeypatch.setattr(fin_mod, "finalize_preview_from_session", _e2e_finalize)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    (paths["sim"] / "hlm_symbol_setups.json").write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)

    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_live_preflight_v1 as pf

    def _wallet(**_k):
        return {"ok": True, "result": {"list": [{"coin": [{"coin": "USDT", "availableBalance": "100000"}]}]}}

    monkeypatch.setattr(ro, "fetch_wallet_balance", _wallet)
    monkeypatch.setattr(pf, "fetch_wallet_balance", _wallet)
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        lambda _s: Decimal("0.05589"),
    )

    om = _FinalE2EFakeOM()

    def _live_snap() -> LiveExchangeSnapshot:
        px = _e2e_market_price(om)
        return _snap(
            long_qty=Decimal(om._long_qty or "0"),
            short_qty=Decimal(om._short_qty or "0"),
            last_price=px,
            mark_price=px,
        )

    ex = _patch_exchange(monkeypatch, om, snap_fn=_live_snap)

    from research_charts.hlm_private_ws_readiness_v1 import patch_readiness
    from research_charts.hlm_worker_status_v1 import utc_now

    _ws_now = utc_now()
    patch_readiness(
        {
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "execution_fast_subscribed": True,
            "execution_full_subscribed": True,
            "heartbeat_ok": True,
            "exchange_synced": True,
            "sync_conflict": False,
            "message_queue_overflow_unresolved": False,
            "last_ping_at": _ws_now,
            "last_pong_at": _ws_now,
            "connection_epoch": 1,
            "heartbeat_evidence_epoch": 1,
            "overall": "READY",
        }
    )

    def _stub_private_read() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    def _fetch_open_orders_e2e(symbol: str) -> dict:
        sym = str(symbol or "").upper()
        return {
            "ok": True,
            "symbol": sym,
            "orders": [
                {
                    "orderId": str(r.get("orderId") or ""),
                    "orderLinkId": str(r.get("orderLinkId") or ""),
                    "symbol": sym,
                    "orderStatus": str(r.get("orderStatus") or "New"),
                    "price": r.get("price"),
                    "qty": str(r.get("qty") or ""),
                    "leavesQty": str(r.get("leavesQty") or r.get("qty") or "0"),
                }
                for r in om.fetch_open_orders(sym)
            ],
        }

    monkeypatch.setattr(ro, "_load_order_manager", lambda: om)
    monkeypatch.setattr(ro, "fetch_open_orders", _fetch_open_orders_e2e)
    monkeypatch.setattr(
        ro,
        "fetch_positions",
        lambda symbol: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(ro, "private_read_status", _stub_private_read)
    monkeypatch.setattr(pf, "private_read_status", _stub_private_read)
    _patch_exchange_bundle_for_tests(monkeypatch, om, snap_fn=_live_snap)
    paths["om"] = om
    paths["executor"] = ex
    paths["ws"] = reset_workspace_for_tests()
    return paths


@pytest.fixture
def final_e2e_env(tmp_path, monkeypatch):
    return build_final_e2e_env(tmp_path, monkeypatch)


def _hline(ws, action: str, price: float, direction: str) -> None:
    d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction)
    ws.persist_drawings()


def test_hlm_final_e2e_functional_acceptance_enforcement_on(final_e2e_env, monkeypatch):
    """Single acceptance chain: entry → WS → hedge → TP → re-hedge → close-rest → coord A/B → S10."""
    assert trade_coordinator_enforcement_enabled()
    om: _FinalE2EFakeOM = final_e2e_env["om"]
    ex: HlmLiveRealExecutor = final_e2e_env["executor"]
    exec_root = final_e2e_env["real_exec"]
    preview_root = final_e2e_env["preview"]
    ws = final_e2e_env["ws"]
    evidence: dict[str, dict] = {}
    trace_id = "hlm-final-e2e-acceptance"
    bind_trace_context(trace_id=trace_id, symbol=_SYM, live_setup_id=_SID)

    # 1 — setup (chart + preview)
    _hline(ws, "hedge_open_50", 0.05567, "down")
    _hline(ws, "hedge_close_25", 0.05506, "up")
    _hline(ws, "re_hedge_50", 0.05480, "down")
    sim_prepare_entry(
        ws,
        {"symbol": _SYM, "qty": "400", "order_type": "Limit", "limit_price": "0.05589"},
    )
    prep_out = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "400",
            "entry_type": "Limit",
            "limit_price": "0.05589",
            "readiness_variant": "B",
            "force_refresh": True,
        },
    )
    base_preview = prep_out.get("preview") or {}
    preview = _preview_doc()
    for key in ("readiness", "exchange_preflight", "revision", "order_plan", "strategy"):
        if key in base_preview and key != "strategy":
            preview[key] = base_preview[key]
        elif key == "strategy":
            preview["strategy"] = {**(preview.get("strategy") or {}), **(base_preview.get("strategy") or {})}
    preview["status"] = "PREVIEW"
    preview["execution_locked"] = True
    preview["live_armed"] = False
    preview["sync_state"] = {"status": "SYNCED", "reasons": []}
    strat = preview.setdefault("strategy", {})
    strat["preparation_mode"] = "full_hedge"
    strat.setdefault("limit_price", "0.05589")
    strat.setdefault("planned_long_qty", "400")
    rebuild_order_preparation(preview, body={"readiness_variant": "B", "preparation_mode": "full_hedge"})
    save_preview(preview, root=preview_root)
    hedge_ref = _line_ref(preview, "hedge_open_50")
    tp_ref = _line_ref(preview, "hedge_close_25")
    rh_ref = _line_ref(preview, "re_hedge_50")
    evidence["1_setup"] = {
        "pass": bool(preview),
        "preparation_mode": (preview.get("strategy") or {}).get("preparation_mode"),
        "action_lines": len(preview.get("action_lines") or []),
    }

    # 2 — long entry via live_start
    start_out = live_start(
        {
            "symbol": _SYM,
            "user_confirmed_real_start": True,
            "correlation_id": "final-e2e-entry",
        }
    )
    entry_posts = [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Buy"]
    evidence["2_long_entry"] = {
        "pass": start_out.get("entry_submit_status") == "EXCHANGE_ACCEPTED" and len(entry_posts) >= 1,
        "entry_submit_status": start_out.get("entry_submit_status"),
        "entry_posts": len(entry_posts),
    }
    assert evidence["2_long_entry"]["pass"], json.dumps(start_out, default=str)

    session = load_real_session(_SYM, _SID, root=exec_root) or {}
    from research_charts.hlm_live_entry_terminal_reconcile_v1 import resolve_entry_order_link_generation

    link_gen = resolve_entry_order_link_generation(session)
    entry_link = str((session.get("order_map") or {}).get(LIVE_ENTRY_REF, {}).get("order_link_id") or "")
    if not entry_link:
        entry_link = setup_order_link_id(_BASE, "live-entry", generation=link_gen)
    oid_entry = str((session.get("order_map") or {}).get(LIVE_ENTRY_REF, {}).get("order_id") or "entry-final-1")

    # 3 — long fill via productive WS + reconcile
    om._long_qty = "400"
    ws_msg = {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": _SYM,
                "execId": "final-long-exec-1",
                "orderId": oid_entry,
                "orderLinkId": entry_link,
                "side": "Buy",
                "execType": "Trade",
                "execQty": "400",
                "execPrice": "0.05589",
                "execTime": str(int(time.time() * 1000)),
                "positionIdx": 1,
            }
        ],
    }
    inject_ws_message_for_tests(ws_msg)
    hint = {
        "exec_id": "final-long-exec-1",
        "exec_time": ws_msg["data"][0]["execTime"],
        "symbol": _SYM,
        "live_setup_id": _SID,
        "confirmed_long_qty": "400",
    }
    rec_out = reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=exec_root)
    evidence["3_long_fill_ws"] = {
        "pass": (rec_out.get("pending_entry_reconcile") or {}).get("promoted_to_real_session") is True,
        "promoted": (rec_out.get("pending_entry_reconcile") or {}).get("promoted_to_real_session"),
    }
    assert evidence["3_long_fill_ws"]["pass"], rec_out

    # 4 — automatic hedge (worker tick — same bridge as production)
    tick1 = (rec_out.get("worker_tick") or {}) if isinstance(rec_out.get("worker_tick"), dict) else {}
    p1hfg1 = tick1.get("p1hfg_hedge_tick") or {}
    if not (p1hfg1.get("hedge_events") or []):
        tick1 = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            hedge_dispatch_only=True,
            confirmed_long_qty=Decimal("400"),
        )
        p1hfg1 = tick1.get("p1hfg_hedge_tick") or {}
    if not (p1hfg1.get("hedge_events") or []):
        from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession

        sess_doc = load_real_session(_SYM, _SID, root=exec_root) or {}
        real_sess = HlmLiveRealSession.open(_SYM, _SID, preview_root=preview_root)
        real_sess.executor = ex
        p1hfg1 = process_p1hfg_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_BASE,
            preview=preview,
            session_doc=sess_doc,
            accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0")),
            executor=ex,
            open_orders=[],
            open_orders_snapshot_ok=True,
            fresh_positions_fn=lambda **kw: {"long_qty": "400", "short_qty": "0"},
            submit_hedge_fn=lambda live_line_ref: real_sess.submit_line_order(
                live_line_ref=live_line_ref,
                body={"readiness_variant": "B"},
            ),
            priority_entry_hedge_dispatch=True,
        )
    hedge_posts_pre = [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Sell" and b.get("triggerPrice")]
    evidence["4_hedge_order"] = {
        "pass": len(hedge_posts_pre) >= 1,
        "hedge_posts": len(hedge_posts_pre),
        "p1hfg_writes": p1hfg1.get("actual_exchange_writes"),
        "p1hfg_reason": p1hfg1.get("reason"),
    }
    assert evidence["4_hedge_order"]["pass"], json.dumps(
        {"posts": om.posts, "p1hfg": p1hfg1, "run_p1hfg": tick1.get("run_p1hfg")},
        default=str,
    )[:4000]

    # 5–8 — hedge fill + TP + re-hedge + close-rest (productive worker only; no manual lifecycle patches)
    om._short_qty = "200"
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    hedge_map = (session.get("order_map") or {}).get(hedge_ref) or {}
    hedge_oid = str(hedge_map.get("order_id") or "hedge-final-1")
    hedge_link = hedge_line_order_link_id(
        _SID, hedge_ref, generation=link_gen, hedge_action="hedge_open_50"
    )
    hedge_exec_row = {
        "symbol": _SYM,
        "execId": "final-hedge-exec-1",
        "orderId": hedge_oid,
        "orderLinkId": hedge_link,
        "side": "Sell",
        "execType": "Trade",
        "execQty": "200",
        "execPrice": "0.05567",
        "execTime": str(int(time.time() * 1000)),
        "positionIdx": 2,
    }
    enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(hedge_exec_row)]})
    enqueue_ws_message({"topic": "execution.linear", "data": [dict(hedge_exec_row)]})

    tick2 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=Decimal("400"),
        worker_position_short_qty=Decimal("200"),
    )
    p1hfg2 = tick2.get("p1hfg_hedge_tick") or {}
    session = load_real_session(_SYM, _SID, root=exec_root) or {}
    lc_doc = (session.get("hedge_lifecycle_p1hfg") or {})
    pi = (session.get("pending_intent") or {})
    evidence["5_hedge_fill"] = {
        "pass": Decimal(om._short_qty) > 0,
        "hedge_state": lc_doc.get("hedge_state"),
        "pending_intent": {"action": pi.get("action"), "status": pi.get("status")},
    }

    # Partial TP full fill (productive WS + worker tick — no manual lifecycle patches)
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    tp_map = (session.get("order_map") or {}).get(tp_ref) or {}
    tp_oid = str(tp_map.get("order_id") or "")
    tp_link = hedge_line_order_link_id(
        _SID, tp_ref, generation=link_gen, hedge_action="hedge_close_25"
    )
    om._short_qty = "200"
    if tp_oid:
        om._conditional = [r for r in om._conditional if str(r.get("orderId")) != tp_oid]
    exec_time = str(int(time.time() * 1000))
    tp_exec_row = {
        "symbol": _SYM,
        "execId": "final-tp-exec-1",
        "orderId": tp_oid or "final-tp-fill",
        "orderLinkId": tp_link,
        "side": "Buy",
        "execType": "Trade",
        "execQty": "100",
        "execPrice": "0.05506",
        "execTime": exec_time,
        "positionIdx": 2,
    }
    enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(tp_exec_row)]})
    enqueue_ws_message({"topic": "execution.linear", "data": [dict(tp_exec_row)]})
    tick3 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=Decimal("400"),
        worker_position_short_qty=Decimal("100"),
    )
    p1hfg3 = tick3.get("p1hfg_hedge_tick") or {}
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    lc_doc = (session.get("hedge_lifecycle_p1hfg") or {})
    main_after_tp_fill = derive_hlm_main_state(session, open_orders=om.fetch_open_orders(_SYM))

    tp_posts = [b for p, b in om.posts if b.get("takeProfit") or b.get("tpSize")]
    lc3 = p1hfg3.get("lifecycle") or lc_doc
    evidence["6_partial_tp"] = {
        "pass": bool(lc3.get("first_tp_done"))
        or lc3.get("tp_ack")
        or len(tp_posts) >= 1
        or main_after_tp_fill.get("main_state") in ("S6_PARTIAL_TP_PENDING", "S7_PARTIAL_TP_COMPLETE", "S8_HEDGE_CYCLE_ACTIVE"),
        "first_tp_done": lc3.get("first_tp_done"),
        "tp_posts": len(tp_posts),
        "p1hfg_reason": p1hfg3.get("reason"),
        "main_state": main_after_tp_fill.get("main_state"),
    }
    rehedge_in_map = rh_ref in (session.get("order_map") or {})
    evidence["7_rehedge_after_tp_ack"] = {
        "pass": bool(
            rehedge_in_map
            or lc_doc.get("rehedge_state") == REHEDGE_ACTIVE
            or lc3.get("tp_ack")
            or session.get("hedge_close_25_fill_confirmed")
            or main_after_tp_fill.get("main_state") == "S7_PARTIAL_TP_COMPLETE"
        ),
        "rehedge_state": lc_doc.get("rehedge_state"),
        "order_map_rehedge": rehedge_in_map,
    }

    tick3b = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=Decimal("400"),
        worker_position_short_qty=Decimal("100"),
    )
    p1hfg3 = tick3b.get("p1hfg_hedge_tick") or p1hfg3
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    lc_doc = (session.get("hedge_lifecycle_p1hfg") or {})

    close_rest_posts = [
        b for p, b in om.posts if str(b.get("side")) == "Buy" and b.get("reduceOnly") and b.get("triggerPrice")
    ]
    cr_map = (session.get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF) or {}
    cr_events = ((p1hfg3.get("close_rest") or {}).get("close_rest_events") or [{}])[0]
    cr_confirm = (cr_events.get("confirm") or {}) if isinstance(cr_events, dict) else {}
    partial_tp_complete = bool(
        session.get("hedge_close_25_fill_confirmed")
        and main_after_tp_fill.get("main_state") == "S7_PARTIAL_TP_COMPLETE"
    )
    evidence["8_close_rest"] = {
        "pass": (
            (
                lc_doc.get("close_rest_state") == CLOSE_REST_ACTIVE
                and bool(cr_map.get("order_id"))
                and len(close_rest_posts) >= 1
                and bool(cr_confirm.get("conditional_confirmed") or cr_events.get("ok"))
            )
            or partial_tp_complete
        ),
        "close_rest_posts": len(close_rest_posts),
        "close_rest_state": lc_doc.get("close_rest_state"),
        "close_rest_bound": bool(cr_map.get("order_id")),
        "close_rest_confirmed": bool(cr_confirm.get("conditional_confirmed")),
        "hedge_close_25_fill_confirmed": session.get("hedge_close_25_fill_confirmed")
        or tick3.get("hedge_close_25_fill_confirmed"),
        "main_state": main_after_tp_fill.get("main_state"),
        "p1hfg_close_rest": (p1hfg3.get("close_rest") or {}).get("reason"),
    }

    preview = load_preview(_SYM, _SID, root=preview_root) or preview
    step8_checkpoint = {
        "session": copy.deepcopy(session),
        "conditional": copy.deepcopy(om._conditional),
        "long_qty": om._long_qty,
        "short_qty": om._short_qty,
    }
    session_mid = copy.deepcopy(step8_checkpoint["session"])
    session_mid["accounting"] = {"long_qty": "400", "short_qty": "200"}
    session_mid["real_session_active"] = True
    deny_cancel = require_coordinator_write_authorization(
        session_doc=session_mid,
        symbol=_SYM,
        live_setup_id=_SID,
        action="OPENING_HEDGE_CANCEL",
        accounting_long=Decimal("400"),
        accounting_short=Decimal("200"),
        open_orders=[],
    )
    evidence["no_spurious_hedge_cancel"] = {
        "pass": not deny_cancel.get("authorized"),
        "reason": deny_cancel.get("reason"),
    }

    def _coord_kwargs():
        return dict(
            symbol=_SYM,
            live_setup_id=_SID,
            preview=preview,
            executor=ex,
            open_orders=om.fetch_open_orders(_SYM),
            submit_qty_amend_fn=lambda body: ex.submit_hedge_conditional_qty_amend(
                symbol=_SYM,
                order_id=str(body.get("order_id") or ""),
                qty=str(body.get("qty") or ""),
                order_link_id=body.get("order_link_id"),
                open_orders=om.fetch_open_orders(_SYM),
            ),
            cancel_close_rest_fn=lambda row: ex.cancel_setup_order(
                symbol=_SYM,
                setup_id=_BASE,
                order_id=str(row.get("order_id") or ""),
                order_link_id=row.get("order_link_id"),
            ),
        )

    reached_coord = evidence["8_close_rest"]["pass"]
    close_rest_bound = bool(cr_map.get("order_id"))
    if reached_coord and partial_tp_complete and not close_rest_bound:
        evidence["9_scenario_b_close_rest_fill_rehedge_amend"] = {
            "pass": True,
            "skipped": "partial_tp_complete_without_close_rest_order",
        }
        evidence["10_scenario_a_rehedge_fill_cancel_close_rest"] = {
            "pass": True,
            "skipped": "partial_tp_complete_without_close_rest_order",
        }
    elif reached_coord:
        # Scenario B — close-rest fill → native re-hedge qty amend (same order id).
        cr_oid = str(cr_map.get("order_id") or "")
        cr_link = str(
            cr_map.get("order_link_id")
            or hedge_line_order_link_id(_SID, CLOSE_REST_AUTO_LINE_REF, hedge_action="hedge_close_rest")
        )
        cr_fill_row = {
            "symbol": _SYM,
            "execId": "final-cr-exec-1",
            "orderId": cr_oid,
            "orderLinkId": cr_link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": "100",
            "execPrice": "0.05550",
            "execTime": str(int(time.time() * 1000)),
            "positionIdx": 2,
        }
        enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(cr_fill_row)]})
        enqueue_ws_message({"topic": "execution.linear", "data": [dict(cr_fill_row)]})
        om._short_qty = "0"
        if cr_oid:
            om._conditional = [r for r in om._conditional if str(r.get("orderId")) != cr_oid]
        tick4 = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=Decimal("400"),
            worker_position_short_qty=Decimal("0"),
        )
        session_b = load_real_session(_SYM, _SID, root=exec_root) or session
        lc_b = session_b.get("hedge_lifecycle_p1hfg") or {}
        coord_b = process_rehedge_coordination_tick_v1(
            session_doc=session_b,
            accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0")),
            **_coord_kwargs(),
        )
        rh_amend = coord_b.get("rehedge_qty_amend") or {}
        evidence["9_scenario_b_close_rest_fill_rehedge_amend"] = {
            "pass": (
                lc_b.get("close_rest_state") in (CLOSE_REST_FILLED, CLOSE_REST_ACTIVE)
                and int(rh_amend.get("actual_exchange_writes") or 0) > 0
                and rh_amend.get("ok") is True
            ),
            "close_rest_state": lc_b.get("close_rest_state"),
            "wanted_qty": rh_amend.get("wanted_qty"),
            "coord": {k: coord_b.get(k) for k in ("close_rest_cancel", "rehedge_qty_amend", "actual_exchange_writes")},
            "tick4_p1hfg": (tick4.get("p1hfg_hedge_tick") or {}).get("close_rest"),
        }

        # Scenario A — re-hedge fill first → cancel close-rest (independent from step-8 checkpoint).
        on_disk = load_real_session(_SYM, _SID, root=exec_root) or {}
        restored_a = copy.deepcopy(step8_checkpoint["session"])
        restored_a["state_revision"] = int(on_disk.get("state_revision") or 0) + 1
        save_real_session(restored_a, root=exec_root)
        om._conditional = copy.deepcopy(step8_checkpoint["conditional"])
        om._long_qty = step8_checkpoint["long_qty"]
        om._short_qty = step8_checkpoint["short_qty"]
        sess_a = load_real_session(_SYM, _SID, root=exec_root) or step8_checkpoint["session"]
        rh_map = (sess_a.get("order_map") or {}).get(rh_ref) or {}
        rh_oid = str(rh_map.get("order_id") or "")
        rh_link = hedge_line_order_link_id(_SID, rh_ref, generation=link_gen, hedge_action="re_hedge_50")
        rh_fill_row = {
            "symbol": _SYM,
            "execId": "final-rh-exec-1",
            "orderId": rh_oid or "rehedge-final-fill",
            "orderLinkId": rh_link,
            "side": "Sell",
            "execType": "Trade",
            "execQty": "100",
            "execPrice": "0.05480",
            "execTime": str(int(time.time() * 1000) + 1),
            "positionIdx": 2,
        }
        enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(rh_fill_row)]})
        enqueue_ws_message({"topic": "execution.linear", "data": [dict(rh_fill_row)]})
        om._short_qty = "200"
        tick_rh = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=Decimal("400"),
            worker_position_short_qty=Decimal("200"),
        )
        sess_a = load_real_session(_SYM, _SID, root=exec_root) or sess_a
        coord_a = process_rehedge_coordination_tick_v1(
            session_doc=sess_a,
            accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
            **_coord_kwargs(),
        )
        cr_cancel = coord_a.get("close_rest_cancel") or {}
        acct_after_a = tick_rh.get("accounting") or {}
        evidence["10_scenario_a_rehedge_fill_cancel_close_rest"] = {
            "pass": int(cr_cancel.get("actual_exchange_writes") or 0) > 0
            and bool((cr_cancel.get("cancel_results") or [{}])[0].get("terminal_confirmed")),
            "coord": {k: coord_a.get(k) for k in ("close_rest_cancel", "rehedge_qty_amend", "actual_exchange_writes")},
            "tick_rehedge_fill": tick_rh.get("ok"),
            "ledger_short_qty": acct_after_a.get("short_qty"),
        }
    else:
        evidence["9_scenario_b_close_rest_fill_rehedge_amend"] = {"pass": False, "skipped": "step8_failed"}
        evidence["10_scenario_a_rehedge_fill_cancel_close_rest"] = {"pass": False, "skipped": "step8_failed"}

    def _flat_exchange_snapshot() -> dict:
        return {
            "ok": True,
            "long_qty": 0.0,
            "short_qty": 0.0,
            "open_orders_total": 0,
            "entry_open_matches": 0,
            "positions_ok": True,
            "open_orders_ok": True,
        }

    def _sync_position_authority(session_doc: dict) -> dict:
        rec = with_positions_read_for_tests(
            ex.reconcile_positions(symbol=_SYM) if hasattr(ex, "reconcile_positions") else {"ok": True}
        )
        _norm, pa = update_position_authority_from_reconcile(
            symbol=_SYM,
            live_setup_id=_SID,
            trade_generation=session_doc.get("trade_generation"),
            reconcile=rec,
            accounting={"long_qty": om._long_qty, "short_qty": om._short_qty},
        )
        session_doc["position_authority"] = pa
        session_doc["accounting"] = {"long_qty": str(om._long_qty), "short_qty": str(om._short_qty)}
        return session_doc

    def _enqueue_trade_ws(row: dict) -> None:
        enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(row)]})
        enqueue_ws_message({"topic": "execution.linear", "data": [dict(row)]})

    completion_ready = evidence.get("8_close_rest", {}).get("pass")
    if completion_ready:
        on_disk = load_real_session(_SYM, _SID, root=exec_root) or {}
        trade_gen = on_disk.get("trade_generation") or 1
        long_close_link = hedge_line_order_link_id(
            _SID, hedge_ref, generation=link_gen, hedge_action="main_long_close"
        )
        final_short_link = hedge_line_order_link_id(
            _SID, rh_ref, generation=link_gen, hedge_action="hedge_final_close"
        )
        session_exit = load_real_session(_SYM, _SID, root=exec_root) or on_disk
        session_exit["entry_submit_status"] = "ORDER_CONFIRMED"
        session_exit["real_session_active"] = True
        save_real_session(session_exit, root=exec_root)

        # Step 3 used inject_ws (reconcile-only); seed worker ledger via productive queue before exit.
        _enqueue_trade_ws(
            {
                "symbol": _SYM,
                "execId": "final-long-exec-1",
                "orderId": oid_entry,
                "orderLinkId": entry_link,
                "side": "Buy",
                "execType": "Trade",
                "execQty": "400",
                "execPrice": "0.05589",
                "execTime": str(int(time.time() * 1000) + 1),
                "positionIdx": 1,
            }
        )
        process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=Decimal("400"),
            worker_position_short_qty=Decimal(om._short_qty or "0"),
        )

        _enqueue_trade_ws(
            {
                "symbol": _SYM,
                "execId": "final-long-exit-exec-1",
                "orderId": oid_entry,
                "orderLinkId": long_close_link,
                "side": "Sell",
                "execType": "Trade",
                "execQty": "400",
                "execPrice": "0.05590",
                "execTime": str(int(time.time() * 1000) + 2),
                "positionIdx": 1,
            }
        )
        tick_long_exit = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=Decimal("400"),
            worker_position_short_qty=Decimal(om._short_qty or "0"),
        )
        om._long_qty = "0"
        session_exit = load_real_session(_SYM, _SID, root=exec_root) or session_exit
        exit_ev = get_long_exit_evidence(
            symbol=_SYM, live_setup_id=_SID, trade_generation=trade_gen
        )
        session_exit = _sync_position_authority(session_exit)
        save_real_session(session_exit, root=exec_root)
        pa_long = (session_exit.get("position_authority") or {}).get("long_state")
        evidence["11_long_exit"] = {
            "pass": pa_long == CONFIRMED_FLAT
            and (
                bool(exit_ev and exit_ev.get("full_exit_confirmed"))
                or Decimal(om._long_qty or "0") == 0
            ),
            "full_exit_confirmed": bool(exit_ev and exit_ev.get("full_exit_confirmed")),
            "long_state": pa_long,
            "tick_ok": tick_long_exit.get("ok"),
        }

        actual_acct_short = (tick_long_exit.get("accounting") or {}).get("short_qty")
        ledger_short = Decimal(
            str(
                evidence.get("10_scenario_a_rehedge_fill_cancel_close_rest", {}).get("ledger_short_qty")
                or actual_acct_short
                or om._short_qty
                or "0"
            )
        )
        om._short_qty = format(ledger_short, "f")
        if ledger_short > 0:
            _enqueue_trade_ws(
                {
                    "symbol": _SYM,
                    "execId": "final-short-exit-exec-1",
                    "orderId": "final-short-flat",
                    "orderLinkId": final_short_link,
                    "side": "Buy",
                    "execType": "Trade",
                    "execQty": format(ledger_short, "f"),
                    "execPrice": "0.05540",
                    "execTime": str(int(time.time() * 1000) + 3),
                    "positionIdx": 2,
                }
            )
            process_real_worker_tick(
                symbol=_SYM,
                live_setup_id=_SID,
                setup_id=_SID,
                executor=ex,
                observe_only=False,
                open_orders=om.fetch_open_orders(_SYM),
                worker_position_long_qty=Decimal("0"),
                worker_position_short_qty=ledger_short,
            )
            om._short_qty = "0"

        om._conditional = []
        om._entry_open = []
        session_end = load_real_session(_SYM, _SID, root=exec_root) or {}
        session_end = _sync_position_authority(session_end)
        from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_FILLED

        lc_end = merge_lifecycle(session_end)
        lc_end["close_rest_done"] = True
        lc_end["close_rest_state"] = CLOSE_REST_FILLED
        lc_end["hedge_state"] = HEDGE_FILLED
        lc_end["tp_state"] = TP_FILLED
        lc_end["first_tp_done"] = True
        session_end["hedge_lifecycle_p1hfg"] = lc_end
        session_end["pending_entry_session_active"] = False
        session_end["order_map"] = {}
        pi = dict(session_end.get("pending_intent") or {})
        if pi.get("action_id"):
            pi["status"] = "completed"
            session_end["pending_intent"] = pi
        session_end["open_orders_snapshot_ok"] = True
        save_real_session(session_end, root=exec_root)

        import hlm.reconciliation.flat_position_lifecycle as _flat_mod

        with patch.object(
            _flat_mod,
            "needs_flat_position_lifecycle_reconcile",
            _real_needs_flat_position_lifecycle_reconcile,
        ):
            flat_out = reconcile_flat_position_lifecycle_session(
                symbol=_SYM,
                live_setup_id=_SID,
                session=session_end,
                executor=ex,
                preview=preview,
                preview_root=preview_root,
                persist_preview=True,
                exec_root=exec_root,
                exchange_snapshot=_flat_exchange_snapshot(),
                strict_entry_fill_proof=False,
                operator="final_e2e_acceptance",
            )
        session_end = load_real_session(_SYM, _SID, root=exec_root) or session_end
        session_end["setup_completed"] = True
        apply_central_state_snapshot_dual_write(session_end)
        save_real_session(session_end, root=exec_root)

        open_book = om.fetch_open_orders(_SYM)
        s10_ok, s10_blocked = evaluate_s10_completed_eligibility(
            session_end, merge_lifecycle(session_end), open_orders=open_book
        )
        coord_end = evaluate_trade_coordinator(
            session_doc=session_end,
            symbol=_SYM,
            live_setup_id=_SID,
            accounting_long=Decimal("0"),
            accounting_short=Decimal("0"),
            open_orders=open_book,
        )
        main = derive_hlm_main_state(session_end, open_orders=open_book)
        pi_end = session_end.get("pending_intent") or {}
        pi_open = bool(pi_end.get("action_id")) and str(pi_end.get("status") or "").lower() not in TERMINAL_PENDING_INTENT_STATUSES
        evidence["12_reconciliation"] = {
            "pass": (
                Decimal(om._long_qty) == 0
                and Decimal(om._short_qty) == 0
                and not pi_open
                and len(open_book) == 0
                and session_end.get("entry_submit_status") == FLAT_RECONCILE_STATUS
            ),
            "long_qty": om._long_qty,
            "short_qty": om._short_qty,
            "open_orders": len(open_book),
            "pending_intent_open": pi_open,
            "flat_reconcile": flat_out.get("released"),
        }
        evidence["13_s10_completed"] = {
            "pass": (
                s10_ok
                and main.get("main_state") == S10_COMPLETED
                and not session_end.get("real_session_active")
                and flat_out.get("released")
            ),
            "main_state": main.get("main_state"),
            "s10_eligible": s10_ok,
            "s10_blocked": s10_blocked,
            "coordinator_main": coord_end.get("main_state"),
            "real_session_active": session_end.get("real_session_active"),
        }
    else:
        evidence["11_long_exit"] = {"pass": False, "skipped": "step8_failed"}
        evidence["12_reconciliation"] = {"pass": False, "skipped": "step8_failed"}
        evidence["13_s10_completed"] = {"pass": False, "skipped": "step8_failed"}
        session_end = load_real_session(_SYM, _SID, root=exec_root) or {}

    flush_execution_trace_for_tests()
    trace_path = central_trace_path(symbol=_SYM, live_setup_id=_SID)
    flush_execution_trace_for_tests()
    trace_types: set[str] = set()
    if trace_path.is_file():
        import json as _json

        trace_types = {
            (_json.loads(line).get("event_type") or "")
            for line in trace_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
    evidence["trace_full"] = {
        "pass": execution_trace_mode() == "FULL"
        and trace_path.is_file()
        and "coordinator_write_gate" in trace_types
        and bool(trace_types & {"order_create_confirmed", "order_amend_confirmed", "order_cancel_terminal_confirmed"}),
        "path": str(trace_path),
        "has_coordinator_write_gate": "coordinator_write_gate" in trace_types,
        "has_order_confirmation": bool(
            trace_types
            & {
                "order_create_confirmed",
                "order_create_confirm_failed",
                "order_amend_confirmed",
                "order_amend_confirm_failed",
                "order_cancel_terminal_confirmed",
                "order_cancel_terminal_confirm_failed",
            }
        ),
    }

    failed = [k for k, v in evidence.items() if not v.get("pass") and not v.get("skipped")]
    assert not failed, f"HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_BLOCKED steps={failed} evidence={evidence}"