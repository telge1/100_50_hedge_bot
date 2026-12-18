"""P1HE-GL in-process E2E — three REAL cycles; START must not use 8s terminal wait."""

from __future__ import annotations

import json
import time
from decimal import Decimal

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_service_v1 import live_prepare, live_start, live_real_line_cancel
from research_charts.hlm_manual_sim_service_v1 import sim_entry_cancel, sim_prepare_entry
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


class _GlFakeOM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self._open: list[dict] = []
        self._history: list[dict] = []
        self._nid = 3000
        self.transport_delay_s = 0.05

    def _post(self, path: str, body: str, timeout: int = 10):  # type: ignore[override]
        raise AssertionError(f"GL-E2E fake OM must not use live Bybit POST {path}")

    def _get(self, path: str, params, timeout: int = 10, **kwargs):  # type: ignore[override,no-untyped-def]
        raise AssertionError(f"GL-E2E fake OM must not use live Bybit GET {path}")

    def place_limit_order(self, payload: OrderPayload):
        time.sleep(self.transport_delay_s)
        self._nid += 1
        body = json.loads(payload.to_json())
        oid = f"gl-{self._nid}"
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
            "symbol": "DOGEUSDT",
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

    def fetch_open_orders(self, symbol, category="linear"):
        return [dict(r) for r in self._open]

    def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
        return [{"info": dict(r)} for r in self.fetch_open_orders(symbol)]

    def cancel_order(self, order_id: str, *, symbol: str | None = None, category: str = "linear") -> bool:
        return self._mark_cancelled(str(order_id)) is not None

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

    def fetch_positions(self, symbol, category="linear"):
        return []

    def fetch_positions_direct(self, symbol, timeout=5):
        return []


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


def _patch_exchange(monkeypatch, om: _GlFakeOM) -> None:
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
def p1hegl_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")

    from research_charts.hlm_limit_amend_quotes_v1 import LimitAmendQuoteSnapshot

    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    paths["sim"].joinpath("hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": "hlm-dogeusdt-p1hegl"}),
        encoding="utf-8",
    )

    import research_charts.hlm_live_finalize_v1 as fin_mod

    def _gl_finalize(session, preview, body, mode, **kwargs):
        if preview is not None:
            preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        return {"ok": True, "mode": str(mode)}

    monkeypatch.setattr(fin_mod, "finalize_preview_from_session", _gl_finalize)

    om = _GlFakeOM()
    _patch_exchange(monkeypatch, om)
    import research_charts.hlm_limit_amend_quotes_v1 as quotes_mod
    import research_charts.hlm_live_entry_amend_v1 as amend_mod

    def _quotes(sym, order_manager=None, max_age_sec=2.0):
        return LimitAmendQuoteSnapshot(
            symbol="DOGEUSDT",
            best_bid=Decimal("0.050"),
            best_ask=Decimal("0.060"),
            last_price=Decimal("0.055"),
            source="gl-test",
            fetched_at=time.time(),
        )

    monkeypatch.setattr(quotes_mod, "fetch_limit_amend_quote_snapshot", _quotes)
    monkeypatch.setattr(amend_mod, "fetch_limit_amend_quote_snapshot", _quotes)

    ws = reset_workspace_for_tests()
    return {"ws": ws, "om": om}


def test_three_cycle_start_fast_path(p1hegl_env):
    ws, om = p1hegl_env["ws"], p1hegl_env["om"]
    sym = "DOGEUSDT"
    timings: list[float] = []

    for cycle in range(3):
        om._open.clear()
        sim_prepare_entry(
            ws,
            {"symbol": sym, "qty": "200", "order_type": "Limit", "limit_price": "0.05459"},
        )
        live_prepare(
            ws,
            {
                "symbol": sym,
                "planned_long_qty": "200",
                "entry_type": "Limit",
                "limit_price": "0.05459",
                "readiness_variant": "A",
            },
        )
        t0 = time.monotonic()
        out = live_start(
            {
                "symbol": sym,
                "user_confirmed_real_start": True,
                "user_confirmed_entry_only_no_hedge": True,
                "correlation_id": f"e2e-cycle-{cycle}",
            }
        )
        elapsed = time.monotonic() - t0
        timings.append(elapsed)
        assert out.get("pending_entry_session_active") or out.get("ok")
        assert out.get("entry_submit_status") == "EXCHANGE_ACCEPTED"
        assert elapsed < 4.0, f"cycle {cycle} START too slow: {elapsed:.2f}s"
        cancel = live_real_line_cancel(
            {
                "symbol": sym,
                "live_line_ref": "live-entry",
                "user_confirmed_immediate": True,
            }
        )
        assert cancel.get("released") or cancel.get("ok")
        sim_entry_cancel(ws, {"symbol": sym})

    assert max(timings) < 4.0
    assert all(t < 8.0 for t in timings)