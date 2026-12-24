"""Mandatory roundtrip: authoritative re-hedge bind survives REAL session reload (LONG/SHORT shared)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import REHEDGE_ACTIVE
from research_charts.hlm_live_rehedge_bind_v1 import bind_rehedge_after_create

SYM = "DOGEUSDT"
LIVE = "hlm-doge-rehedge-bind-live"
RH_REF = "ll-rh-roundtrip"
TP_REF = "ll-tp-keep"
TG = 60
TRIGGER = Decimal("0.05480")


@pytest.fixture
def bind_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_test_bybit_network_guard_v1 import install_hlm_test_bybit_network_guard
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    install_hlm_test_bybit_network_guard(monkeypatch)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        SYM,
        {"symbol": SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    yield {"real_exec": iso["real_exec"]}


def _order_row(*, oid: str, link: str) -> dict:
    return {
        "orderId": oid,
        "orderLinkId": link,
        "symbol": SYM,
        "side": "Sell",
        "qty": "100",
        "triggerPrice": format(TRIGGER, "f"),
        "reduceOnly": False,
    }


def _session(primary_side: str, exec_root) -> dict:
    from research_charts.hlm_live_real_store_v1 import save_real_session

    doc = {
        "symbol": SYM,
        "live_setup_id": LIVE,
        "trade_generation": TG,
        "entry_order_link_generation": 1,
        "primary_side": primary_side,
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "hedge_close_25_fill_confirmed_generation": TG,
        "order_map": {
            TP_REF: {"order_id": "tp-persist-1", "hedge_action": "hedge_close_25", "generation": 1},
        },
        "hedge_lifecycle_p1hfg": {"first_tp_done": True, "tp_state": "TP_FILLED"},
    }
    save_real_session(doc, root=exec_root)
    return doc


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_authoritative_rehedge_binding_roundtrip_survives_reload(bind_env, primary_side: str) -> None:
    """Productive bind + mutate_real_session; reload must retain RH row and trade_generation."""
    from research_charts.hlm_live_real_store_v1 import load_real_session

    exec_root = bind_env["real_exec"]
    link = "h:bind-roundtrip:rh:g60"
    oid = "rh-oid-roundtrip-1"
    sess = _session(primary_side, exec_root)

    class _OM:
        def fetch_open_orders_direct(self, *args, **kwargs):
            return [_order_row(oid=oid, link=link)]

        def fetch_open_orders(self, *args, **kwargs):
            return [_order_row(oid=oid, link=link)]

    out = bind_rehedge_after_create(
        session_doc=sess,
        preview=None,
        live_line_ref=RH_REF,
        line={"order_link_id": link, "sim_drawing_id": "d-rh"},
        expected_qty=Decimal("100"),
        expected_trigger=TRIGGER,
        executor=SimpleNamespace(_om_or_load=_OM, reconcile_positions=lambda **kw: {}),
        symbol=SYM,
        open_orders_before=[],
        prepared_order_link_id=link,
        trade_generation=TG,
    )
    assert out.get("bound") is True, out
    persist = out.get("authoritative_binding_persist") or {}
    assert persist.get("persisted") is True, persist

    reloaded = load_real_session(SYM, LIVE, root=exec_root) or {}
    rh = (reloaded.get("order_map") or {}).get(RH_REF) or {}
    assert rh.get("order_id") == oid
    assert rh.get("trade_generation") == TG
    tp = (reloaded.get("order_map") or {}).get(TP_REF) or {}
    assert tp.get("order_id") == "tp-persist-1"
    assert reloaded.get("hedge_close_25_fill_confirmed") is True
    assert reloaded.get("hedge_close_25_fill_confirmed_generation") == TG
    lc = reloaded.get("hedge_lifecycle_p1hfg") or {}
    assert lc.get("rehedge_state") == REHEDGE_ACTIVE
    assert lc.get("rehedge_order_id") == oid