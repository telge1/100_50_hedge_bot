"""Mandatory roundtrip: authoritative re-hedge bind survives REAL session reload (LONG/SHORT shared)."""

from __future__ import annotations

import copy
import importlib.util
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import REHEDGE_ACTIVE, REHEDGE_FILLED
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


def _order_row(*, oid: str, link: str, primary_side: str = "long") -> dict:
    if primary_side == "short":
        side, position_idx = "Buy", 1
    else:
        side, position_idx = "Sell", 2
    return {
        "orderId": oid,
        "orderLinkId": link,
        "symbol": SYM,
        "side": side,
        "positionIdx": position_idx,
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
            return [_order_row(oid=oid, link=link, primary_side=primary_side)]

        def fetch_open_orders(self, *args, **kwargs):
            return [_order_row(oid=oid, link=link, primary_side=primary_side)]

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


@pytest.fixture
def phase2_regression(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parent / "test_hlm_phase2_execution_accounting_recovery_v1.py"
    spec = importlib.util.spec_from_file_location("phase2_regression", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    for env in module.ph2_env_fixture(tmp_path, monkeypatch):
        yield module, env


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_late_bind_preserves_filled_after_productive_accounting(
    phase2_regression, monkeypatch, primary_side: str
) -> None:
    """Spätbind after productive REHEDGE_FILLED; disk lifecycle must stay FILLED."""
    from research_charts.hlm_live_real_store_v1 import load_real_session

    ph2, env = phase2_regression
    oid = "phase3-late-bind-same-order"
    events = list(
        ph2._productive_rehedge_unequal_entry_link_gen_ticks(
            env, monkeypatch, primary_side=primary_side, filled_first=False, order_id=oid
        )
    )
    _, order, booked, _, ledger_qty = events[-1]
    assert booked == ledger_qty == 100
    before = ph2._load(env["iso"])
    ph2._assert_rehedge(before, complete=True, authoritative=True)
    row = before["order_map"]["rh1"]
    link = order["data"][0]["orderLinkId"]
    assert row["order_id"] == oid and row["order_link_id"] == link
    confirmation = before["exchange_lifecycle_confirmations"]["re_hedge_50"]
    transport_row = {
        "orderId": oid,
        "orderLinkId": link,
        "symbol": ph2.SYM,
        "qty": "100",
        "side": order["data"][0]["side"],
        "positionIdx": order["data"][0]["positionIdx"],
        "triggerPrice": "0.04600",
        "reduceOnly": False,
    }

    class _OpenOrdersTransport:
        def fetch_open_orders_direct(self, *args, **kwargs):
            return [transport_row]

        fetch_open_orders = fetch_open_orders_direct

    out = bind_rehedge_after_create(
        session_doc=before,
        preview=None,
        live_line_ref="rh1",
        line={"order_link_id": link},
        expected_qty=Decimal(100),
        expected_trigger=Decimal("0.04600"),
        executor=SimpleNamespace(_om_or_load=_OpenOrdersTransport, reconcile_positions=lambda **kw: {}),
        symbol=ph2.SYM,
        open_orders_before=[{"orderId": "different-order"}],
        prepared_order_link_id=link,
        trade_generation=ph2.TG,
    )
    assert out.get("bound") is True, out
    assert (out.get("authoritative_binding_persist") or {}).get("persisted") is True
    after = ph2._load(env["iso"])
    assert after["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_FILLED
    assert after["exchange_lifecycle_confirmations"]["re_hedge_50"] == confirmation
    reloaded = load_real_session(ph2.SYM, ph2.LIVE, root=env["iso"]["real_exec"]) or {}
    rh = (reloaded.get("order_map") or {}).get("rh1") or {}
    assert rh.get("order_id") == oid
    assert rh.get("trade_generation") == ph2.TG


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_late_bind_stale_session_doc_preserves_filled_on_disk(
    phase2_regression, monkeypatch, primary_side: str
) -> None:
    """Stale in-memory session_doc must not regress disk FILLED (mutator uses stored state)."""
    ph2, env = phase2_regression
    oid = "phase3-late-bind-stale-doc"
    list(
        ph2._productive_rehedge_unequal_entry_link_gen_ticks(
            env, monkeypatch, primary_side=primary_side, filled_first=False, order_id=oid
        )
    )
    fresh = ph2._load(env["iso"])
    ph2._assert_rehedge(fresh, complete=True, authoritative=True)
    row = fresh["order_map"]["rh1"]
    link = row["order_link_id"]
    stale = copy.deepcopy(fresh)
    stale["trade_generation"] = 0
    stale["hedge_lifecycle_p1hfg"]["rehedge_state"] = REHEDGE_ACTIVE
    if "trade_generation" in (stale.get("order_map") or {}).get("rh1", {}):
        del stale["order_map"]["rh1"]["trade_generation"]

    if primary_side == "short":
        rh_side, rh_idx = "Buy", 1
    else:
        rh_side, rh_idx = "Sell", 2
    transport_row = {
        "orderId": oid,
        "orderLinkId": link,
        "symbol": ph2.SYM,
        "qty": "100",
        "side": rh_side,
        "positionIdx": rh_idx,
        "triggerPrice": "0.04600",
        "reduceOnly": False,
    }

    class _OpenOrdersTransport:
        def fetch_open_orders_direct(self, *args, **kwargs):
            return [transport_row]

        fetch_open_orders = fetch_open_orders_direct

    out = bind_rehedge_after_create(
        session_doc=stale,
        preview=None,
        live_line_ref="rh1",
        line={"order_link_id": link},
        expected_qty=Decimal(100),
        expected_trigger=Decimal("0.04600"),
        executor=SimpleNamespace(_om_or_load=_OpenOrdersTransport, reconcile_positions=lambda **kw: {}),
        symbol=ph2.SYM,
        open_orders_before=[{"orderId": "other-order"}],
        prepared_order_link_id=link,
        trade_generation=ph2.TG,
    )
    assert out.get("bound") is True, out
    after = ph2._load(env["iso"])
    assert after["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_FILLED
    assert (after.get("order_map") or {}).get("rh1", {}).get("trade_generation") == ph2.TG


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_bind_new_order_after_prior_filled_sets_active(bind_env, primary_side: str) -> None:
    """New order_id after prior FILLED cycle must persist ACTIVE (case 3)."""
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session

    exec_root = bind_env["real_exec"]
    old_oid = "rh-filled-prior"
    new_oid = "rh-new-cycle-order"
    old_link = "h:old:rh:link"
    new_link = "h:new:rh:link"
    doc = {
        "symbol": SYM,
        "live_setup_id": LIVE,
        "trade_generation": TG,
        "entry_order_link_generation": 1,
        "primary_side": primary_side,
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "hedge_close_25_fill_confirmed_generation": TG,
        "order_map": {TP_REF: {"order_id": "tp-persist-1", "hedge_action": "hedge_close_25", "generation": 1}},
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "tp_state": "TP_FILLED",
            "rehedge_state": REHEDGE_FILLED,
            "rehedge_order_id": old_oid,
            "rehedge_order_link_id": old_link,
        },
    }
    save_real_session(doc, root=exec_root)
    sess = load_real_session(SYM, LIVE, root=exec_root) or doc

    class _OM:
        def fetch_open_orders_direct(self, *args, **kwargs):
            return [_order_row(oid=new_oid, link=new_link, primary_side=primary_side)]

        fetch_open_orders = fetch_open_orders_direct

    out = bind_rehedge_after_create(
        session_doc=sess,
        preview=None,
        live_line_ref=RH_REF,
        line={"order_link_id": new_link, "sim_drawing_id": "d-rh-new"},
        expected_qty=Decimal("100"),
        expected_trigger=TRIGGER,
        executor=SimpleNamespace(_om_or_load=_OM, reconcile_positions=lambda **kw: {}),
        symbol=SYM,
        open_orders_before=[],
        prepared_order_link_id=new_link,
        trade_generation=TG,
    )
    assert out.get("bound") is True, out
    reloaded = load_real_session(SYM, LIVE, root=exec_root) or {}
    lc = reloaded.get("hedge_lifecycle_p1hfg") or {}
    assert lc.get("rehedge_state") == REHEDGE_ACTIVE
    assert lc.get("rehedge_order_id") == new_oid
    rh = (reloaded.get("order_map") or {}).get(RH_REF) or {}
    assert rh.get("order_id") == new_oid
    assert rh.get("trade_generation") == TG


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_rehedge_execution_retry_no_second_create_after_filled_bind(
    phase2_regression, monkeypatch, primary_side: str
) -> None:
    """After durable FILLED bind identity, automatic re-hedge create must not run again."""
    from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1

    ph2, env = phase2_regression
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    oid = "phase3-retry-no-second-create"
    list(
        ph2._productive_rehedge_unequal_entry_link_gen_ticks(
            env, monkeypatch, primary_side=primary_side, filled_first=False, order_id=oid
        )
    )
    disk = ph2._load(env["iso"])
    ph2._assert_rehedge(disk, complete=True, authoritative=True)
    retry = process_automatic_rehedge_v1(
        symbol=ph2.SYM,
        live_setup_id=ph2.LIVE,
        session_doc=disk,
        preview=None,
        accounting=None,
        executor=None,
        submit_rehedge_fn=lambda prep: {"ok": True, "actual_exchange_writes": 1},
    )
    assert retry.get("skipped") is True
    assert retry.get("reason") == "rehedge_already_handled"
    assert int(retry.get("actual_exchange_writes") or 0) == 0