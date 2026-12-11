"""P0 — REAL PREPARE LONG independent of Manual SIM Lab activation."""

from __future__ import annotations

import json
import os
import time
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload

from research_charts.hlm_hedge_service_v1 import assign_hedge_action, hlm_status, list_hedge_lines
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_real_store_v1 import load_real_session
from research_charts.hlm_live_service_v1 import live_prepare, live_start
from research_charts.hlm_live_store_v1 import live_setup_id_from_hedge
from research_charts.hlm_manual_sim_lab_v1 import _lab_path, load_bundle, sim_setup_id
from research_charts.hlm_manual_sim_service_v1 import sim_entry_fill, sim_prepare_entry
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
_SETUP = "hlm-p0-real-prepare"
_REPO = Path(__file__).resolve().parents[4]


class _P0FakeOM(BybitOrderManager):
    """Canonical BybitOrderManager fake for REAL START (P1HE-GL pattern)."""

    def __init__(self) -> None:
        super().__init__("", "")
        self._open: list[dict] = []
        self._nid = 9000

    def _post(self, path: str, body: str, timeout: int = 10):  # type: ignore[override]
        raise AssertionError(f"P0 fake OM must not use live Bybit POST {path}")

    def _get(self, path: str, params, timeout: int = 10, **kwargs):  # type: ignore[override,no-untyped-def]
        raise AssertionError(f"P0 fake OM must not use live Bybit GET {path}")

    def place_limit_order(self, payload: OrderPayload):
        self._nid += 1
        body = json.loads(payload.to_json())
        oid = f"p0-limit-{self._nid}"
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

    def fetch_order_history(self, symbol, category="linear", order_id=None, order_link_id=None, limit=20):
        return []

    def fetch_positions(self, symbol, category="linear"):
        return []

    def fetch_positions_direct(self, symbol, timeout=5):
        return []


def _patch_exchange_p0(monkeypatch, om: _P0FakeOM) -> None:
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_live_preflight_v1 as pf
    import research_charts.hlm_canonical_order_manager_v1 as cam

    loader = lambda **kwargs: om  # noqa: E731
    monkeypatch.setattr(ro, "_load_order_manager", lambda: om)
    monkeypatch.setattr(cam, "load_canonical_order_manager", loader)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.load_canonical_order_manager", loader)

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
                    "cumExecQty": str(r.get("cumExecQty") or "0"),
                }
                for r in om.fetch_open_orders(sym)
            ],
        }

    monkeypatch.setattr(ro, "fetch_open_orders", _fetch_open_orders_e2e)
    monkeypatch.setattr(
        ro,
        "fetch_positions",
        lambda symbol: {"ok": True, "long": [], "short": []},
    )

    def _stub_wallet_balance(account_type: str = "UNIFIED") -> dict:
        return {
            "ok": True,
            "result": {
                "list": [
                    {
                        "coin": [{"coin": "USDT", "availableBalance": "100000"}],
                        "totalAvailableBalance": "100000",
                    }
                ]
            },
        }

    monkeypatch.setattr(ro, "fetch_wallet_balance", _stub_wallet_balance)
    monkeypatch.setattr(pf, "fetch_wallet_balance", _stub_wallet_balance)
    monkeypatch.setattr(
        pf,
        "fetch_linear_last_price_public",
        lambda _sym: Decimal("0.048500"),
    )

    def _stub_private_read() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    monkeypatch.setattr(ro, "private_read_status", _stub_private_read)
    monkeypatch.setattr(pf, "private_read_status", _stub_private_read)

    from research_charts.hlm_limit_amend_quotes_v1 import LimitAmendQuoteSnapshot
    import research_charts.hlm_limit_amend_quotes_v1 as quotes_mod
    import research_charts.hlm_live_entry_amend_v1 as amend_mod

    def _quotes(sym, order_manager=None, max_age_sec=2.0):
        return LimitAmendQuoteSnapshot(
            symbol=_SYM,
            best_bid=Decimal("0.048"),
            best_ask=Decimal("0.049"),
            last_price=Decimal("0.0485"),
            source="p0-test",
            fetched_at=time.time(),
        )

    monkeypatch.setattr(quotes_mod, "fetch_limit_amend_quote_snapshot", _quotes)
    monkeypatch.setattr(amend_mod, "fetch_limit_amend_quote_snapshot", _quotes)


def _stub_private_ws_ready_for_real_start() -> None:
    """REAL primary-entry submit requires private WS readiness; prepare paths do not."""
    from research_charts.hlm_private_ws_readiness_v1 import patch_readiness
    from research_charts.hlm_worker_status_v1 import utc_now

    now = utc_now()
    patch_readiness(
        {
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "execution_full_subscribed": True,
            "heartbeat_ok": True,
            "exchange_synced": True,
            "sync_conflict": False,
            "message_queue_overflow_unresolved": False,
            "last_ping_at": now,
            "last_pong_at": now,
            "connection_epoch": 1,
            "overall": "READY",
        }
    )


@pytest.fixture(autouse=True)
def _p0_clear_readonly_exchange_flags(monkeypatch):
    for key in (
        "HLM_FORBID_LIVE_EXCHANGE_WRITES",
        "HLM_AUDIT_READ_ONLY",
        "HLM_DIAGNOSTIC_READ_ONLY",
        "HLM_IN_PROCESS_DIAGNOSTIC",
    ):
        monkeypatch.delenv(key, raising=False)
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("HLM_TEST_ISOLATION_ACTIVE") == "1":
        monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


@pytest.fixture
def p0_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "p0")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    pools = os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(_REPO.parent / "pools+ob+delta_bot"))
    monkeypatch.setenv("POOLS_OB_DELTA_BOT_ROOT", pools)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    paths["sim"].joinpath("hlm_symbol_setups.json").write_text(
        json.dumps({_SYM: _SETUP}),
        encoding="utf-8",
    )

    import research_charts.hlm_live_finalize_v1 as fin_mod

    def _gl_finalize(session, preview, body, mode, **kwargs):
        if preview is not None:
            preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        return {"ok": True, "mode": str(mode)}

    monkeypatch.setattr(fin_mod, "finalize_preview_from_session", _gl_finalize)
    om = _P0FakeOM()
    _patch_exchange_p0(monkeypatch, om)
    ws = reset_workspace_for_tests()
    return {"ws": ws, "om": om, "paths": paths}


def _hline(ws, action: str, price: float, direction: str) -> str:
    d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action=action,
        trigger_direction=direction,
        drawing_lane="live",
    )
    ws.persist_drawings()
    return d.drawing_id


def _sim_ledger_bytes(setup: str) -> bytes | None:
    sid = sim_setup_id(setup, _SYM)
    path = _lab_path(sid, _SYM)
    if not path.is_file():
        return None
    return path.read_bytes()


def test_real_prepare_empty_without_sim_bundle(p0_env):
    ws = p0_env["ws"]
    assert list_hedge_lines(ws, symbol=_SYM) == []
    assert _sim_ledger_bytes(_SETUP) is None

    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "500",
            "entry_type": "Market",
            "force_refresh": True,
        },
    )
    assert prep.get("ok") is not False
    strat = (prep.get("preview") or {}).get("strategy") or {}
    assert str(strat.get("planned_long_qty")) == "500"
    assert strat.get("preparation_mode") == "entry_only"
    assert _sim_ledger_bytes(_SETUP) is None

    st = hlm_status(ws, symbol=_SYM)
    assert st.get("mode") != "MANUAL_LAB_PREPARED"
    assert st.get("simulation_lab") is not True


def test_real_market_prepare(p0_env):
    ws = p0_env["ws"]
    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "400",
            "entry_type": "Market",
            "force_refresh": True,
        },
    )
    strat = (prep["preview"] or {}).get("strategy") or {}
    assert strat.get("entry_type") == "Market"
    assert strat.get("limit_price") in (None, "")


def test_real_limit_prepare(p0_env):
    ws = p0_env["ws"]
    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.048475",
            "force_refresh": True,
        },
    )
    strat = (prep["preview"] or {}).get("strategy") or {}
    assert strat.get("entry_type") == "Limit"
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    want = format(round_trade_price(_SYM, Decimal("0.048475")), "f")
    assert strat.get("limit_price") == want


def test_real_prepare_hedge_lines_and_order_plan(p0_env):
    ws = p0_env["ws"]
    tp = _hline(ws, "hedge_open_50", 0.04902, "down")
    _hline(ws, "hedge_close_25", 0.04883, "down")
    _hline(ws, "re_hedge_50", 0.04858, "down")

    prep = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "500",
            "entry_type": "Market",
            "force_refresh": True,
        },
    )
    prev = prep["preview"]
    assert prev["strategy"]["preparation_mode"] == "full_hedge"
    actions = {row["hedge_action"] for row in prev.get("action_lines") or []}
    assert actions == {"hedge_open_50", "hedge_close_25", "re_hedge_50"}
    by_action = {row["hedge_action"]: row for row in prev["action_lines"]}
    assert by_action["hedge_open_50"]["sim_drawing_id"] == tp
    plan_actions = {row["action"] for row in prev.get("order_plan") or []}
    assert plan_actions >= {"hedge_open_50", "hedge_close_25", "re_hedge_50"}


def test_real_start_after_real_only_prepare(p0_env):
    from research_charts.hlm_live_service_v1 import live_validate, validate_preview_doc
    from research_charts.hlm_private_ws_readiness_v1 import assert_ready_for_primary_entry

    _stub_private_ws_ready_for_real_start()
    assert assert_ready_for_primary_entry().get("ok") is True

    ws = p0_env["ws"]
    prep = live_prepare(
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
    vdoc = validate_preview_doc(prep["preview"])
    assert vdoc.get("ready_for_start") is True, vdoc
    out = live_start(
        {
            "symbol": _SYM,
            "user_confirmed_real_start": True,
            "user_confirmed_entry_only_no_hedge": True,
        }
    )
    assert out.get("entry_submit_status") == "EXCHANGE_ACCEPTED" or out.get("ok"), (
        out.get("reason"),
        out.get("real_start_error"),
        out.get("gate_error"),
    )
    sid = live_setup_id_from_hedge(_SETUP)
    sess = load_real_session(_SYM, sid) or {}
    assert sess.get("real_session_active") or out.get("pending_entry_session_active")


def test_sim_prepare_and_manual_fill_unchanged(p0_env):
    ws = p0_env["ws"]
    body = sim_prepare_entry(
        ws,
        {
            "symbol": _SYM,
            "order_type": "Limit",
            "qty": "500",
            "limit_price": "0.048475",
        },
    )
    assert body.get("ok") is True
    assert body["pending_entry"]["status"] == "PREPARED_SIM"
    st = hlm_status(ws, symbol=_SYM)
    assert st["mode"] == "MANUAL_LAB_PREPARED"

    fill = sim_entry_fill(ws, {"symbol": _SYM})
    assert fill.get("ok") is not False
    bundle = load_bundle(symbol=_SYM, hedge_setup_id=_SETUP)
    assert bundle is not None
    assert bundle.pending_entry is None
    assert len(bundle.fills) >= 1


def test_real_prepare_leaves_existing_sim_bundle_unchanged(p0_env):
    ws = p0_env["ws"]
    sim_prepare_entry(
        ws,
        {
            "symbol": _SYM,
            "order_type": "Limit",
            "qty": "500",
            "limit_price": "0.048475",
        },
    )
    before = _sim_ledger_bytes(_SETUP)
    assert before is not None

    live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "600",
            "entry_type": "Limit",
            "limit_price": "0.04890",
            "force_refresh": True,
        },
    )
    after = _sim_ledger_bytes(_SETUP)
    assert after == before


def test_sim_prepare_does_not_modify_real_session(p0_env):
    from research_charts.hlm_live_service_v1 import live_validate

    ws = p0_env["ws"]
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
    _stub_private_ws_ready_for_real_start()
    start = live_start(
        {
            "symbol": _SYM,
            "user_confirmed_real_start": True,
            "user_confirmed_entry_only_no_hedge": True,
        }
    )
    assert start.get("entry_submit_status") == "EXCHANGE_ACCEPTED" or start.get("ok"), start.get("reason")
    sid = live_setup_id_from_hedge(_SETUP)
    before = deepcopy(load_real_session(_SYM, sid) or {})

    sim_prepare_entry(
        ws,
        {
            "symbol": _SYM,
            "order_type": "Limit",
            "qty": "333",
            "limit_price": "0.04700",
        },
    )
    after = load_real_session(_SYM, sid) or {}
    assert after.get("order_map") == before.get("order_map")
    assert after.get("real_session_active") == before.get("real_session_active")
    assert (after.get("hedge_lifecycle_p1hfg") or {}) == (before.get("hedge_lifecycle_p1hfg") or {})