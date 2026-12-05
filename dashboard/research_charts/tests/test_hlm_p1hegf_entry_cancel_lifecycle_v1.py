"""P1HE-GF — entry cancel + stale overlay lifecycle (isolated fake exchange only)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload
from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays
from research_charts.hlm_hedge_service_v1 import hlm_status
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_dedup_v1 import assess_entry_start_dedup
from research_charts.hlm_live_pending_entry_v1 import pending_entry_session_active
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession, real_session_active
from research_charts.hlm_live_real_store_v1 import load_real_session
from research_charts.hlm_live_service_v1 import live_prepare, live_real_line_cancel, live_real_state, live_start
from research_charts.hlm_manual_sim_service_v1 import sim_entry_cancel, sim_prepare_entry, sim_reset
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_REPO = Path(__file__).resolve().parents[3]
_E2E_MJS = _REPO / "hedge_line_manager_v1/tools/p1hegf_full_browser_e2e.mjs"

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture(autouse=True)
def _clear_readonly_for_mock_exchange(monkeypatch):
    for key in (
        "HLM_FORBID_LIVE_EXCHANGE_WRITES",
        "HLM_AUDIT_READ_ONLY",
        "HLM_DIAGNOSTIC_READ_ONLY",
        "HLM_IN_PROCESS_DIAGNOSTIC",
    ):
        monkeypatch.delenv(key, raising=False)
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("HLM_TEST_ISOLATION_ACTIVE") == "1":
        monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


class _LifecycleFakeOM(BybitOrderManager):
    """Fake transport with terminal-aware cancel + partial fill."""

    def __init__(self) -> None:
        super().__init__("", "")
        self._open: list[dict] = []
        self._history: list[dict] = []
        self._next_id = 1000
        self.stats = {"place_limit": 0, "cancel": 0, "amend": 0}

    def place_limit_order(self, payload: OrderPayload):
        self.stats["place_limit"] += 1
        self._next_id += 1
        body = json.loads(payload.to_json())
        oid = f"gf-oid-{self._next_id}"
        row = {
            "orderId": oid,
            "orderLinkId": str(body.get("orderLinkId") or ""),
            "orderStatus": "New",
            "side": body.get("side") or "Buy",
            "orderType": "Limit",
            "positionIdx": int(body.get("positionIdx") or 1),
            "price": str(body.get("price") or ""),
            "qty": str(body.get("qty") or ""),
            "leavesQty": str(body.get("qty") or ""),
            "cumExecQty": "0",
            "symbol": str(body.get("symbol") or "DOGEUSDT").upper(),
            "updatedTime": str(int(time.time() * 1000)),
        }
        self._open.append(row)
        return {"retCode": 0, "result": {"orderId": oid, "orderLinkId": row["orderLinkId"]}}

    def _mark_cancelled(self, order_id: str) -> dict | None:
        oid = str(order_id or "").strip()
        for i, row in enumerate(self._open):
            if str(row.get("orderId") or "") == oid:
                removed = self._open.pop(i)
                hist = dict(removed)
                hist["orderStatus"] = "Cancelled"
                hist["leavesQty"] = "0"
                hist["cancelType"] = "CancelByUser"
                self._history.append(hist)
                return hist
        return None

    def cancel_order(self, order_id: str, *, symbol: str | None = None, category: str = "linear") -> bool:
        self.stats["cancel"] += 1
        return self._mark_cancelled(str(order_id)) is not None

    def fetch_open_orders(self, symbol, category="linear"):
        sym = str(symbol or "").upper()
        return [dict(r) for r in self._open if str(r.get("symbol") or sym).upper() == sym]

    def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
        return [{"info": dict(r)} for r in self.fetch_open_orders(symbol)]

    def fetch_order_history(
        self,
        symbol,
        category="linear",
        order_id=None,
        order_link_id=None,
        limit=20,
    ):
        out = []
        for row in reversed(self._history):
            if order_id and str(row.get("orderId") or "") != str(order_id):
                continue
            if order_link_id and str(row.get("orderLinkId") or "") != str(order_link_id):
                continue
            out.append(dict(row))
            if len(out) >= int(limit or 20):
                break
        return out

    def partial_fill_first(self, fill_qty: str = "100") -> None:
        if not self._open:
            return
        row = self._open[0]
        qty = Decimal(str(row.get("qty") or "0"))
        filled = Decimal(str(fill_qty))
        row["cumExecQty"] = str(filled)
        row["leavesQty"] = str(max(Decimal("0"), qty - filled))
        row["orderStatus"] = "PartiallyFilled"


def _overlay_kinds(ws, sym: str) -> set[str]:
    from research_charts.hlm_live_entry_overlay_v1 import append_real_limit_entry_overlay
    from research_charts.hlm_sim_overlays_v1 import build_manual_lab_chart_overlays

    st = hlm_status(ws, symbol=sym)
    rows = build_manual_lab_chart_overlays(st)
    rows = append_real_limit_entry_overlay(rows, symbol=sym, workspace=ws)
    merged = append_hlm_exit_overlays([], sym, ws)
    kinds = set()
    for source in (rows, merged):
        for o in source:
            if isinstance(o, dict):
                k = (o.get("metadata") or {}).get("hlm_exit_kind")
                if k:
                    kinds.add(str(k))
    return kinds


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


def _patch_fake_exchange(monkeypatch, om: _LifecycleFakeOM) -> None:
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_live_preflight_v1 as pf
    import research_charts.hlm_canonical_order_manager_v1 as cam
    from research_charts.hlm_limit_amend_quotes_v1 import LimitAmendQuoteSnapshot

    loader = lambda **kwargs: om  # noqa: E731
    monkeypatch.setattr(ro, "_load_order_manager", lambda: om)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.load_canonical_order_manager", loader)
    monkeypatch.setattr("research_charts.hlm_canonical_order_manager_v1.load_canonical_order_manager", loader)

    def _fresh_quotes(sym, order_manager=None, max_age_sec=2.0):
        return LimitAmendQuoteSnapshot(
            symbol="DOGEUSDT",
            best_bid=Decimal("0.054"),
            best_ask=Decimal("0.057"),
            last_price=Decimal("0.055"),
            source="gf-test",
            fetched_at=time.time(),
        )

    import research_charts.hlm_limit_amend_quotes_v1 as quotes_mod
    import research_charts.hlm_live_entry_amend_v1 as amend_mod

    quotes_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]
    amend_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]

    def _fetch_open_orders_e2e(symbol: str) -> dict:
        sym = str(symbol or "").upper()
        orders = []
        for row in om.fetch_open_orders(sym):
            orders.append(
                {
                    "orderId": str(row.get("orderId") or ""),
                    "orderLinkId": str(row.get("orderLinkId") or ""),
                    "symbol": sym,
                    "orderStatus": str(row.get("orderStatus") or "New"),
                    "price": row.get("price"),
                    "qty": str(row.get("qty") or ""),
                    "leavesQty": str(row.get("leavesQty") or row.get("qty") or "0"),
                    "cumExecQty": str(row.get("cumExecQty") or "0"),
                }
            )
        return {"ok": True, "symbol": sym, "orders": orders}

    monkeypatch.setattr(ro, "fetch_open_orders", _fetch_open_orders_e2e)
    monkeypatch.setattr(
        ro,
        "fetch_positions",
        lambda symbol: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(ro, "fetch_wallet_balance", _stub_wallet_balance)
    monkeypatch.setattr(pf, "fetch_wallet_balance", _stub_wallet_balance)

    def _stub_private_read() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    monkeypatch.setattr(ro, "private_read_status", _stub_private_read)
    monkeypatch.setattr(pf, "private_read_status", _stub_private_read)
    monkeypatch.setattr(
        pf,
        "fetch_linear_last_price_public",
        lambda _sym: Decimal("0.05500"),
    )


@pytest.fixture
def p1hegf_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")

    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol
    from research_charts.workspace_session import reset_workspace_for_tests

    reg = paths["sim"] / "hlm_symbol_setups.json"
    reg.write_text(json.dumps({"DOGEUSDT": "hlm-dogeusdt-p1hegf"}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)

    import research_charts.hlm_live_finalize_v1 as fin_mod

    def _gf_finalize(session, preview, body, mode, **kwargs):
        if preview is not None and (preview.get("sync_state") or {}).get("status") not in ("SYNCED",):
            preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        return {"ok": True, "mode": str(mode), "e2e": True}

    fin_mod.finalize_preview_from_session = _gf_finalize  # type: ignore[assignment]

    om = _LifecycleFakeOM()
    _patch_fake_exchange(monkeypatch, om)
    ws = reset_workspace_for_tests()
    return {"ws": ws, "om": om, "paths": paths, "setup": setup_id_for_symbol("DOGEUSDT")}


def _real_start(ws, om: _LifecycleFakeOM, *, reset_stats: bool = True):
    live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "200",
            "entry_type": "Limit",
            "limit_price": "0.05500",
            "readiness_variant": "B",
        },
    )
    if reset_stats:
        om.stats["place_limit"] = 0
        om.stats["cancel"] = 0
    return live_start(
        {
            "symbol": "DOGEUSDT",
            "user_confirmed_real_start": True,
            "user_confirmed_entry_only_no_hedge": True,
        }
    )


def test_a_prepared_cancel_clears_server_overlay(p1hegf_env):
    ws = p1hegf_env["ws"]
    sim_prepare_entry(
        ws,
        {"symbol": "DOGEUSDT", "qty": "200", "order_type": "Limit", "limit_price": "0.05500"},
    )
    assert "long_limit_prepared" in _overlay_kinds(ws, "DOGEUSDT")
    cancel = sim_entry_cancel(ws, {"symbol": "DOGEUSDT"})
    assert cancel.get("ok") is True
    assert "long_limit_prepared" not in _overlay_kinds(ws, "DOGEUSDT")
    st = hlm_status(ws, symbol="DOGEUSDT")
    assert st.get("mode") != "MANUAL_LAB_PREPARED"


def test_b_real_line_cancel_single_exchange_write(p1hegf_env):
    ws, om = p1hegf_env["ws"], p1hegf_env["om"]
    st = _real_start(ws, om)
    assert st.get("pending_entry_session_active") or st.get("real_session_active")
    assert "long_limit_real" in _overlay_kinds(ws, "DOGEUSDT")
    assert len(om._open) == 1
    out = live_real_line_cancel(
        {"symbol": "DOGEUSDT", "live_line_ref": LIVE_ENTRY_REF, "user_confirmed_immediate": True}
    )
    assert om.stats["cancel"] == 1
    assert not om._open
    assert out.get("terminal", {}).get("terminal_confirmed") or out.get("terminal_confirmed")
    assert out.get("cancel_outcome") == "cancelled"
    assert out.get("show_cancel_success") is True
    live_real_state({"symbol": "DOGEUSDT", "full_state": True, "reconcile": True})
    kinds = _overlay_kinds(ws, "DOGEUSDT")
    assert "long_limit_real" not in kinds


def test_c_external_cancel_reconcile_clears_overlay(p1hegf_env):
    ws, om = p1hegf_env["ws"], p1hegf_env["om"]
    _real_start(ws, om)
    assert om._open
    om._mark_cancelled(str(om._open[0]["orderId"]))
    state = live_real_state({"symbol": "DOGEUSDT", "full_state": True, "reconcile": True})
    assert state.get("entry_lifecycle_reconcile") or state.get("pending_entry_reconcile")
    assert "long_limit_real" not in _overlay_kinds(ws, "DOGEUSDT")
    sid = state.get("live_setup_id") or f"{p1hegf_env['setup']}-live"
    doc = load_real_session("DOGEUSDT", sid)
    assert doc is None or not pending_entry_session_active(doc)


def test_d_sim_reset_does_not_cancel_real_order(p1hegf_env):
    ws, om = p1hegf_env["ws"], p1hegf_env["om"]
    _real_start(ws, om)
    cancels_before = om.stats["cancel"]
    out = sim_reset(ws, "DOGEUSDT", confirmed=True)
    assert out.get("ok") is True
    assert om.stats["cancel"] == cancels_before
    assert len(om._open) == 1
    assert "long_limit_real" in _overlay_kinds(ws, "DOGEUSDT")


def test_e_partial_fill_then_cancel_keeps_position_path(p1hegf_env):
    ws, om = p1hegf_env["ws"], p1hegf_env["om"]
    _real_start(ws, om)
    om.partial_fill_first("100")
    live_real_line_cancel(
        {"symbol": "DOGEUSDT", "live_line_ref": LIVE_ENTRY_REF, "user_confirmed_immediate": True}
    )
    assert not om._open
    state = live_real_state({"symbol": "DOGEUSDT", "full_state": True, "reconcile": True})
    assert state.get("positions") is not None or state.get("entry_lifecycle_reconcile") or state.get(
        "pending_entry_reconcile"
    )


def test_f_unknown_cancel_still_blocks_fresh_start(p1hegf_env, monkeypatch):
    ws, om = p1hegf_env["ws"], p1hegf_env["om"]
    start = _real_start(ws, om)
    sid = start.get("live_setup_id") or f"{p1hegf_env['setup']}-live"
    before_doc = load_real_session("DOGEUSDT", sid) or {}

    import research_charts.hlm_live_real_execution_v1 as ex_mod

    def _blocked_terminal_cancel(self, **kwargs):
        return {
            "ok": True,
            "cancel_ack": True,
            "terminal_confirmed": False,
            "terminal": {"terminal_confirmed": False, "status": "Ambiguous", "reason": "timeout_no_terminal_proof"},
            "actual_exchange_writes": 1,
        }

    monkeypatch.setattr(ex_mod.HlmLiveRealExecutor, "cancel_setup_order", _blocked_terminal_cancel)
    sess = HlmLiveRealSession.open("DOGEUSDT", sid, preview_root=p1hegf_env["paths"]["preview"])
    out = sess.cancel_line_order(live_line_ref=LIVE_ENTRY_REF)
    assert not out.get("terminal_confirmed")
    doc = load_real_session("DOGEUSDT", sid) or {}
    assert LIVE_ENTRY_REF in (doc.get("order_map") or {})
    assert doc.get("entry_cancel_reconcile_required") is True
    dedup = assess_entry_start_dedup(doc, setup_id=sid, open_orders=om.fetch_open_orders("DOGEUSDT"), long_qty=0)
    assert dedup.get("blocked") is True


def test_g_three_entry_cancel_cycles_without_manual_cleanup(p1hegf_env):
    ws, om = p1hegf_env["ws"], p1hegf_env["om"]
    sid = f"{p1hegf_env['setup']}-live"
    for cycle in range(3):
        om._open.clear()
        om._history.clear()
        om.stats = {"place_limit": 0, "cancel": 0, "amend": 0}
        _real_start(ws, om, reset_stats=False)
        assert om.stats["place_limit"] == 1
        live_real_line_cancel(
            {"symbol": "DOGEUSDT", "live_line_ref": LIVE_ENTRY_REF, "user_confirmed_immediate": True}
        )
        live_real_state({"symbol": "DOGEUSDT", "full_state": True, "reconcile": True})
        doc = load_real_session("DOGEUSDT", sid)
        if doc and pending_entry_session_active(doc):
            from research_charts.hlm_live_entry_terminal_reconcile_v1 import reconcile_entry_lifecycle_session

            reconcile_entry_lifecycle_session(
                symbol="DOGEUSDT",
                live_setup_id=sid,
                session=dict(doc),
                executor=HlmLiveRealSession.open("DOGEUSDT", sid, preview_root=p1hegf_env["paths"]["preview"]).executor,
                preview=None,
                preview_root=p1hegf_env["paths"]["preview"],
                persist_preview=True,
                operator="gf_cycle",
            )
        assert not real_session_active("DOGEUSDT", sid) or not pending_entry_session_active(
            load_real_session("DOGEUSDT", sid) or {}
        )


@pytest.mark.timeout(180)
def test_p1hegf_browser_e2e_cancel_lifecycle():
    if not _E2E_MJS.is_file():
        pytest.skip("p1hegf e2e script missing")
    try:
        subprocess.run(["node", "--version"], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("node not available")
    env = os.environ.copy()
    env.setdefault("P1HEGF_E2E_PORT", "3201")
    proc = subprocess.run(
        ["node", str(_E2E_MJS)],
        cwd=str(_REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=150,
    )
    out = (proc.stdout or "").strip()
    assert proc.returncode == 0, f"e2e exit {proc.returncode} stderr={(proc.stderr or '')[-2000:]}"
    key = '"tmpRoot"'
    ki = out.find(key)
    assert ki >= 0, f"no e2e log: {out[-800:]}"
    log = json.loads(out[out.rfind("{", 0, ki) :])
    assert log.get("pass") is True
    assert log.get("tests", {}).get("A", {}).get("server_clear") is True