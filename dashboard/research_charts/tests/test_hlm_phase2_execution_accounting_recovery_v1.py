"""SHORT Phase 2 (§5.19) execution accounting recovery — productive chain, transport-only simulation.

R4 qualified pairs → R2 re-hedge completion → R3A/R3B REST identity/handoff →
R5 closure evidence → R1 common lifecycle + targeted pending persistence.
Ledger fills are booked exclusively through the productive worker apply path
(engine._try_apply); only exchange transport (REST execution list, positions,
DL007 order manager) is simulated. No hand-set ledger fills.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.execution.order_ownership import setup_order_link_id

SYM = "DOGEUSDT"
SETUP = "hlm-dogeusdt-baee881d"
LIVE = "hlm-dogeusdt-baee881d-live"
TG = 60

R5_SETUP = "hlm-short-dbe"
R5_LIVE = "hlm-short-dbe-live"
R5_BOUND_OID = "b-short_tp-order"


@pytest.fixture
def ph2_env(tmp_path, monkeypatch):
    yield from ph2_env_fixture(tmp_path, monkeypatch)


def ph2_env_fixture(tmp_path, monkeypatch):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_test_bybit_network_guard_v1 import install_hlm_test_bybit_network_guard
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    install_hlm_test_bybit_network_guard(monkeypatch)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(SYM, {"symbol": SYM, "tick_size": "0.00001", "qty_step": "1",
                                 "min_order_qty": "1", "price_scale": 5})
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    from research_charts import hlm_setup_registry_v1 as reg

    reg._save({SYM: SETUP})
    from research_charts.hlm_order_authority_v1 import clear_order_authority_store
    from research_charts.hlm_position_authority_v1 import clear_position_authority_store

    clear_order_authority_store()
    clear_position_authority_store()
    yield {"iso": iso, "worker_dir": worker_dir}
    clear_instrument_cache_for_tests()


def _raw(eid, oid, link, side, qty, idx=2, etime="1"):
    return {
        "symbol": SYM, "execId": eid, "orderId": oid, "orderLinkId": link,
        "side": side, "execType": "Trade", "execQty": str(qty), "execPrice": "0.046",
        "execTime": etime, "positionIdx": idx, "execFee": "0", "feeCurrency": "USDT",
    }


def _apply_raw(engine, st, raw, action, source="full"):
    from research_charts.hlm_fast_execution_v1 import classify_raw_execution

    ev = classify_raw_execution(raw, source=source, seen_exec_ids=set())
    assert ev is not None, raw
    status, merged = st.merge_book.ingest_raw_execution(ev)
    result = engine._try_apply(st, merged, action, status)
    return result, merged


def _session(**kw):
    doc = {
        "symbol": SYM,
        "live_setup_id": LIVE,
        "trade_generation": TG,
        "real_session_active": True,
        "entry_order_link_generation": 60,
        "primary_side": "long",
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_FILLED", "hedge_cum_filled_qty": "200",
                                  "first_tp_done": True},
    }
    doc.update(kw)
    return doc


def _save(sess, iso):
    from research_charts.hlm_live_real_store_v1 import save_real_session

    save_real_session(sess, root=iso["real_exec"])


def _load(iso):
    from research_charts.hlm_live_real_store_v1 import load_real_session

    return load_real_session(SYM, LIVE, root=iso["real_exec"]) or {}


def _ledger_cum(st, oid):
    return sum((f.qty for f in st.fills if f.order_id == oid), Decimal("0"))


def _engine(ph2_env):
    from research_charts.hlm_live_real_worker_bridge_v1 import get_engine

    engine = get_engine(symbol=SYM, setup_id=LIVE)
    st = engine.ensure_setup(SYM, SETUP)
    return engine, st


def _seed_opens(engine, st):
    from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN

    _apply_raw(engine, st, _raw("seed-open", "open-oid", "h:bb600d70:93a63ce0:g60", "Buy", "500", idx=1), MAIN_LONG_OPEN)
    _apply_raw(engine, st, _raw("seed-hedge", "hedge-oid", "h:bb600d70:d13c7aa6:g60", "Sell", "250", idx=2, etime="0"), HEDGE_OPEN_50)


def _tp_session():
    sess = _session(order_map={
        "ll-tp": {"order_id": "oid-a", "order_link_id": "ll-a", "hedge_action": "hedge_close_25",
                  "partial_tp_qty": "125", "trade_generation": TG, "live_setup_id": LIVE},
        "ll-tp2": {"order_id": "oid-b", "order_link_id": "ll-b", "hedge_action": "hedge_close_25",
                   "partial_tp_qty": "125", "trade_generation": TG, "live_setup_id": LIVE},
        "ll-h": {"order_id": "hedge-oid", "order_link_id": "h:bb600d70:d13c7aa6:g60", "hedge_action": "hedge_open_50"},
    })
    sess["hedge_lifecycle_p1hfg"].update({"tp_state": "TP_ACTIVE", "tp_ack": True,
                                          "tp_order_id": "oid-a", "tp_submitted_qty": "125"})
    return sess


def _book_shared_tp_fills(engine, st):
    from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25

    _apply_raw(engine, st, _raw("shared-e", "oid-b", "ll-b", "Buy", "125", etime="1"), HEDGE_CLOSE_25)
    _apply_raw(engine, st, _raw("shared-e", "oid-a", "ll-a", "Buy", "125", etime="2"), HEDGE_CLOSE_25)
    engine._persist_fills(st)


# --------------------------------------------------------------------- R4
def test_r4_shared_exec_id_applies_only_bound_order(ph2_env):
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
        apply_worker_applied_fill_exchange_lifecycle,
        _mark_lifecycle_write_pending,
    )

    iso = ph2_env["iso"]
    sess = _tp_session()
    _save(sess, iso)
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    _book_shared_tp_fills(engine, st)
    assert _ledger_cum(st, "oid-a") == Decimal("125") and _ledger_cum(st, "oid-b") == Decimal("125")

    _mark_lifecycle_write_pending(sess, "hedge_close_25")
    outcomes = apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=list(st.fills), applied_execution_ids=[],
        applied_fill_orders=[("shared-e", "oid-a")])
    assert [o.get("order_id") for o in outcomes] == ["oid-a"]
    elc = (sess.get("exchange_lifecycle_confirmations") or {}).get("hedge_close_25") or {}
    assert elc.get("order_id") == "oid-a"
    assert sess.get("hedge_close_25_fill_confirmed") is True
    assert "execution_accounting_pending" not in sess

    # Bare execId without any composite pair must remain inert (no fallback).
    bare = _tp_session()
    out_bare = apply_worker_applied_fill_exchange_lifecycle(
        bare, fills=list(st.fills), applied_execution_ids=["shared-e"], applied_fill_orders=[])
    assert out_bare == []
    # With pending recovery, only the bound order's composite pair qualifies.
    _mark_lifecycle_write_pending(bare, "hedge_close_25")
    out_pending = apply_worker_applied_fill_exchange_lifecycle(
        bare, fills=list(st.fills), applied_execution_ids=["shared-e"], applied_fill_orders=[])
    assert [o.get("order_id") for o in out_pending] == ["oid-a"]


def test_r4_pending_only_rejects_ambiguous_foreign_and_stale_binding(ph2_env):
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
        apply_worker_applied_fill_exchange_lifecycle,
        _mark_lifecycle_write_pending,
    )

    iso = ph2_env["iso"]
    _save(_tp_session(), iso)
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    _book_shared_tp_fills(engine, st)

    # Ambiguous: no lifecycle/elc binding, two candidate orders in order_map.
    amb = _tp_session()
    amb["hedge_lifecycle_p1hfg"] = {"tp_state": "TP_ACTIVE"}
    _mark_lifecycle_write_pending(amb, "hedge_close_25")
    out_amb = apply_worker_applied_fill_exchange_lifecycle(
        amb, fills=list(st.fills), applied_execution_ids=[], applied_fill_orders=None)
    assert out_amb == []
    assert amb.get("execution_accounting_pending") == {"hedge_close_25": True}

    # Foreign: bound order is oid-a but only oid-b fills are pending-recoverable candidates -> none applied.
    foreign = _tp_session()
    foreign_fills = [f for f in st.fills if f.order_id != "oid-a"]
    _mark_lifecycle_write_pending(foreign, "hedge_close_25")
    out_foreign = apply_worker_applied_fill_exchange_lifecycle(
        foreign, fills=foreign_fills, applied_execution_ids=[], applied_fill_orders=None)
    assert out_foreign == []

    # Stale: confirmation row belongs to a previous generation.
    stale = _tp_session()
    stale["exchange_lifecycle_confirmations"] = {
        "hedge_close_25": {"order_id": "oid-a", "trade_generation": TG - 1}}
    _mark_lifecycle_write_pending(stale, "hedge_close_25")
    out_stale = apply_worker_applied_fill_exchange_lifecycle(
        stale, fills=list(st.fills), applied_execution_ids=[], applied_fill_orders=None)
    assert out_stale == []
    assert stale.get("execution_accounting_pending") == {"hedge_close_25": True}

    stale = _tp_session()
    stale["order_map"]["ll-tp"]["trade_generation"] = TG - 1
    stale["hedge_lifecycle_p1hfg"]["trade_generation"] = TG - 1
    _mark_lifecycle_write_pending(stale, "hedge_close_25")
    assert apply_worker_applied_fill_exchange_lifecycle(
        stale, fills=list(st.fills), applied_execution_ids=[], applied_fill_orders=[]
    ) == []
    assert stale["execution_accounting_pending"] == {"hedge_close_25": True}

    # Setup-foreign fill (same order, other worker setup) is not a recovery pair.
    import dataclasses as _dc

    foreign_setup_fills = [
        _dc.replace(f, hedge_setup_id="other-setup") if f.order_id == "oid-a" else f
        for f in st.fills
    ]
    setup_foreign = _tp_session()
    _mark_lifecycle_write_pending(setup_foreign, "hedge_close_25")
    out_setup = apply_worker_applied_fill_exchange_lifecycle(
        setup_foreign, fills=foreign_setup_fills, applied_execution_ids=[], applied_fill_orders=None)
    assert out_setup == []


# --------------------------------------------------------------------- R2
def _rh_session():
    sess = _session(order_map={
        "rh1": {"order_id": "rh-oid", "order_link_id": "rh-link", "hedge_action": "re_hedge_50",
                "generation": TG},
    })
    sess["hedge_lifecycle_p1hfg"].update({
        "rehedge_state": "REHEDGE_ACTIVE", "rehedge_order_id": "rh-oid",
        "rehedge_submitted_qty": "100",
    })
    return sess


def _rh_ticks(ph2_env, monkeypatch, *, filled_first):
    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview

    sess = _rh_session()
    link = setup_order_link_id(SETUP, "re-hedge-50", generation=TG)
    sess["order_map"]["rh1"]["order_link_id"] = link
    sess["hedge_lifecycle_p1hfg"]["rehedge_order_link_id"] = link
    _save(sess, ph2_env["iso"])
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    engine._persist_fills(st)
    sess = _load(ph2_env["iso"])
    sess["confirmed_position_snapshot"] = {
        "status": "confirmed", "trade_generation": TG, "long_qty": "500", "short_qty": "250",
        "ledger_revision": st.accounting.ledger_revision, "position_revision": "ph2-r2",
        "fill_count": st.accounting.fill_count,
    }
    _save(sess, ph2_env["iso"])
    save_preview({"symbol": SYM, "live_setup_id": LIVE, "primary_side": "long",
                  "strategy": {"primary_side": "long"},
                  "action_lines": [{"hedge_action": "re_hedge_50", "live_line_ref": "rh1",
                                    "trigger_price_exchange": "0.04600", "trigger_direction": "down"}]},
                 root=resolve_live_preview_dir())
    position = 250
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", lambda sym: {
        "ok": True, "symbol": sym, "source": "bybit_position_list", "order_writes_disabled": True,
        "long": [{"symbol": sym, "positionIdx": 1, "size": "500", "avgPrice": "0.046"}],
        "short": [{"symbol": sym, "positionIdx": 2, "size": str(position), "avgPrice": "0.046"}],
    })
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
                        lambda sym: {"ok": True, "symbol": sym, "orders": [], "order_writes_disabled": True})
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    order = {"topic": "order.linear", "data": [{"symbol": SYM, "orderId": "rh-oid", "orderLinkId": link,
             "orderStatus": "Filled", "cumExecQty": "100", "updatedTime": "1700000001000",
             "positionIdx": 2, "side": "Sell"}]}
    fills = [{"topic": "execution.linear", "data": [
        _raw(f"rh-tick-{i}", "rh-oid", link, "Sell", qty, etime=str(1700000000000 + i))
    ]} for i, qty in enumerate((40, 60), 1)]
    queue = _message_queue()
    assert not queue
    steps = [order, *fills] if filled_first else [*fills, order]
    for msg in steps:
        if msg in fills:
            position += int(msg["data"][0]["execQty"])
        queue.append(msg)
        assert _tick_ws_ingest_only().get("ok")
        disk = _load(ph2_env["iso"])
        _, reloaded = _engine(ph2_env)
        yield msg, order, position - 250, disk, _ledger_cum(reloaded, "rh-oid")
    assert _tick_ws_ingest_only().get("ok")  # no new events


def _assert_rehedge(disk, *, complete, authoritative):
    conf = disk["exchange_lifecycle_confirmations"]["re_hedge_50"]
    assert conf["accounting_complete"] is complete, disk
    assert (disk["hedge_lifecycle_p1hfg"]["rehedge_state"] == "REHEDGE_FILLED") is complete
    assert bool((disk.get("execution_accounting_pending") or {}).get("re_hedge_50")) is not complete
    assert (conf["order_status"] == "Filled") is authoritative
    if authoritative:
        assert Decimal(str(conf["cum_exec_qty"])) == 100


def test_r2_rehedge_40_60_waits_for_current_filled_observation(ph2_env, monkeypatch):
    for msg, order, booked, disk, ledger_qty in _rh_ticks(ph2_env, monkeypatch, filled_first=False):
        assert ledger_qty == booked
        _assert_rehedge(disk, complete=msg is order, authoritative=msg is order)


def test_r2_filled_with_open_deficit_does_not_complete_rehedge(ph2_env, monkeypatch):
    for _msg, _order, booked, disk, ledger_qty in _rh_ticks(ph2_env, monkeypatch, filled_first=True):
        assert ledger_qty == booked
        _assert_rehedge(disk, complete=booked == 100, authoritative=True)


def test_r2_new_order_does_not_inherit_prior_accounting_completion(ph2_env, monkeypatch):
    from research_charts.hlm_live_real_store_v1 import mutate_real_session
    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue

    for *_args, disk, _qty in _rh_ticks(ph2_env, monkeypatch, filled_first=True):
        pass
    assert disk["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is True
    link = setup_order_link_id(SETUP, "re-hedge-50", generation=TG + 1)

    def replace(doc):
        doc["hedge_lifecycle_p1hfg"].update(
            rehedge_order_id="rh-oid-2", rehedge_order_link_id=link, rehedge_state="REHEDGE_ACTIVE"
        )
        doc["order_map"]["rh1"].update(order_id="rh-oid-2", order_link_id=link, is_filled=False)

    mutate_real_session(SYM, LIVE, replace)
    _message_queue().append({"topic": "execution.linear", "data": [
        _raw("rh-replacement", "rh-oid-2", link, "Sell", "10", etime="1700000000003")
    ]})
    assert _tick_ws_ingest_only().get("ok")
    _, reloaded = _engine(ph2_env)
    assert _ledger_cum(reloaded, "rh-oid-2") == 10
    disk = _load(ph2_env["iso"])
    assert disk["exchange_lifecycle_confirmations"]["re_hedge_50"]["order_id"] == "rh-oid-2"
    _assert_rehedge(disk, complete=False, authoritative=False)


def _bind_productive_rehedge_map(
    ph2_env, monkeypatch, *, primary_side: str, entry_link_gen: int, order_id: str = "rh-oid"
):
    from types import SimpleNamespace

    from research_charts.hlm_live_conditional_prepare_v1 import prepare_buy_stop_market_conditional
    from research_charts.hlm_live_rehedge_bind_v1 import bind_rehedge_after_create
    from research_charts.hlm_live_rehedge_prepare_v1 import prepare_automatic_rehedge
    from research_charts.hlm_logical_order_link_v1 import resolve_order_link_generation

    trigger = Decimal("0.04600")
    ref = "rh1"
    sess = _session(primary_side=primary_side, order_map={})
    sess["entry_order_link_generation"] = entry_link_gen
    sess["hedge_lifecycle_p1hfg"].update(
        {"rehedge_state": "REHEDGE_ACTIVE", "rehedge_submitted_qty": "100"}
    )
    if primary_side == "short":
        prep = prepare_buy_stop_market_conditional(
            symbol=SYM,
            live_setup_id=LIVE,
            live_line_ref=ref,
            revision=1,
            hedge_action="re_hedge_50",
            trigger_price=trigger,
            trigger_direction="down",
            qty=Decimal(100),
            session_doc=sess,
        )
        order_row = {
            "symbol": SYM,
            "orderId": order_id,
            "orderLinkId": prep["order_link_id"],
            "side": "Buy",
            "positionIdx": 1,
            "qty": "100",
            "triggerPrice": str(trigger),
            "reduceOnly": False,
        }
        meta = {
            "fill_side": "Buy",
            "fill_idx": 1,
            "long_qty": "200",
            "short_qty": "500",
            "hedge_start": 200,
            "preview_primary": "short",
        }
    else:
        link_gen = resolve_order_link_generation(
            sess, hedge_action="re_hedge_50", live_line_ref=ref
        )
        prep = prepare_automatic_rehedge(
            symbol=SYM,
            live_setup_id=LIVE,
            live_line_ref=ref,
            revision=1,
            trigger_price=str(trigger),
            trigger_direction="down",
            qty=Decimal(100),
            generation=link_gen,
        )
        order_row = {
            "symbol": SYM,
            "orderId": order_id,
            "orderLinkId": prep["order_link_id"],
            "side": "Sell",
            "positionIdx": 2,
            "qty": "100",
            "triggerPrice": str(trigger),
            "reduceOnly": False,
        }
        meta = {
            "fill_side": "Sell",
            "fill_idx": 2,
            "long_qty": "500",
            "short_qty": "250",
            "hedge_start": 250,
            "preview_primary": "long",
        }
    link = prep["order_link_id"]

    class _OM:
        def fetch_open_orders_direct(self, *args, **kwargs):
            return [order_row]

        def fetch_open_orders(self, *args, **kwargs):
            return [order_row]

    binding = bind_rehedge_after_create(
        session_doc=sess,
        preview=None,
        live_line_ref=ref,
        line={"order_link_id": link},
        expected_qty=Decimal(100),
        expected_trigger=trigger,
        executor=SimpleNamespace(_om_or_load=_OM, reconcile_positions=lambda **kw: {}),
        symbol=SYM,
        open_orders_before=[{"orderId": "other"}],
        prepared_order_link_id=link,
        trade_generation=TG,
    )
    assert binding.get("bound"), binding
    row = sess["order_map"][ref]
    assert row["generation"] == entry_link_gen
    assert row["trade_generation"] == TG
    from research_charts.hlm_logical_order_link_v1 import persist_logical_order_identity, resolve_order_link_generation

    link_gen = resolve_order_link_generation(
        sess, hedge_action="re_hedge_50", live_line_ref=ref
    )
    persist_logical_order_identity(
        sess,
        live_line_ref=ref,
        hedge_action="re_hedge_50",
        order_link_id=link,
        order_link_generation=link_gen,
    )
    _save(sess, ph2_env["iso"])
    return link, meta, order_row


def _productive_rehedge_unequal_entry_link_gen_ticks(
    ph2_env, monkeypatch, *, primary_side: str, filled_first: bool, order_id: str
):
    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview

    _message_queue().clear()
    link, meta, order_row = _bind_productive_rehedge_map(
        ph2_env,
        monkeypatch,
        primary_side=primary_side,
        entry_link_gen=TG - 1,
        order_id=order_id,
    )
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    engine._persist_fills(st)
    sess = _load(ph2_env["iso"])
    sess["confirmed_position_snapshot"] = {
        "status": "confirmed",
        "trade_generation": TG,
        "long_qty": meta["long_qty"],
        "short_qty": meta["short_qty"],
        "ledger_revision": st.accounting.ledger_revision,
        "position_revision": "ph2-r2-gen",
        "fill_count": st.accounting.fill_count,
    }
    _save(sess, ph2_env["iso"])
    save_preview(
        {
            "symbol": SYM,
            "live_setup_id": LIVE,
            "primary_side": meta["preview_primary"],
            "strategy": {"primary_side": meta["preview_primary"]},
            "action_lines": [
                {
                    "hedge_action": "re_hedge_50",
                    "live_line_ref": "rh1",
                    "trigger_price_exchange": "0.04600",
                    "trigger_direction": "down",
                }
            ],
        },
        root=resolve_live_preview_dir(),
    )
    hedge_pos = [meta["hedge_start"]]

    def _fetch_positions(sym):
        long_sz = meta["long_qty"]
        short_sz = meta["short_qty"]
        if primary_side == "short":
            long_sz = str(hedge_pos[0])
        else:
            short_sz = str(hedge_pos[0])
        return {
            "ok": True,
            "symbol": sym,
            "source": "bybit_position_list",
            "order_writes_disabled": True,
            "long": [{"symbol": sym, "positionIdx": 1, "size": long_sz, "avgPrice": "0.046"}],
            "short": [{"symbol": sym, "positionIdx": 2, "size": short_sz, "avgPrice": "0.046"}],
        }

    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions", _fetch_positions
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "symbol": sym, "orders": [], "order_writes_disabled": True},
    )
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    order = {
        "topic": "order.linear",
        "data": [
            {
                "symbol": SYM,
                "orderId": order_id,
                "orderLinkId": link,
                "orderStatus": "Filled",
                "cumExecQty": "100",
                "updatedTime": "1700000001000",
                "positionIdx": meta["fill_idx"],
                "side": meta["fill_side"],
            }
        ],
    }
    fills = [
        {
            "topic": "execution.linear",
            "data": [
                _raw(
                    f"rh-gen-{order_id}-{i}",
                    order_id,
                    link,
                    meta["fill_side"],
                    qty,
                    idx=meta["fill_idx"],
                    etime=str(1700000000000 + i),
                )
            ],
        }
        for i, qty in enumerate((40, 60), 1)
    ]
    queue = _message_queue()
    assert not queue
    steps = [order, *fills] if filled_first else [*fills, order]
    for msg in steps:
        if msg in fills:
            hedge_pos[0] += int(msg["data"][0]["execQty"])
        queue.append(msg)
        assert _tick_ws_ingest_only().get("ok")
        disk = _load(ph2_env["iso"])
        _, reloaded = _engine(ph2_env)
        booked = hedge_pos[0] - meta["hedge_start"]
        yield msg, order, booked, disk, _ledger_cum(reloaded, order_id)
    assert _tick_ws_ingest_only().get("ok")


def _run_productive_rehedge_generation_parity(ph2_env, monkeypatch, *, primary_side: str):
    for seq, filled_first in enumerate((False, True)):
        order_id = f"rh-oid-gen{seq}"
        for msg, order, booked, disk, ledger_qty in _productive_rehedge_unequal_entry_link_gen_ticks(
            ph2_env,
            monkeypatch,
            primary_side=primary_side,
            filled_first=filled_first,
            order_id=order_id,
        ):
            assert ledger_qty == booked
            if filled_first:
                _assert_rehedge(disk, complete=booked == 100, authoritative=True)
            else:
                _assert_rehedge(disk, complete=msg is order, authoritative=msg is order)
            if booked == 40:
                assert disk["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is False
        _, reloaded = _engine(ph2_env)
        ledger_before = _ledger_cum(reloaded, order_id)
        disk_before = _load(ph2_env["iso"])
        assert disk_before["hedge_lifecycle_p1hfg"]["rehedge_state"] == "REHEDGE_FILLED"
        assert _tick_ws_ingest_only().get("ok")
        _, reloaded2 = _engine(ph2_env)
        assert _ledger_cum(reloaded2, order_id) == ledger_before
        disk_after = _load(ph2_env["iso"])
        assert disk_after["hedge_lifecycle_p1hfg"]["rehedge_state"] == "REHEDGE_FILLED"
        assert disk_after["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is True


def test_r2_productive_rehedge_trade_generation_persisted_long_unequal_entry_link_gen(
    ph2_env, monkeypatch
):
    _run_productive_rehedge_generation_parity(ph2_env, monkeypatch, primary_side="long")


def test_r2_productive_rehedge_trade_generation_persisted_short_unequal_entry_link_gen(
    ph2_env, monkeypatch
):
    _run_productive_rehedge_generation_parity(ph2_env, monkeypatch, primary_side="short")


# ------------------------------------------------------------------ Step 7 (§5.25.1 test-only)
def _step7_add_close_rest_active(sess: dict, *, cr_oid: str = "cr-oid-step7") -> None:
    from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_ACTIVE
    from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF

    lc = dict(sess.get("hedge_lifecycle_p1hfg") or {})
    lc.update(
        {
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": "TP_FILLED",
            "close_rest_state": CLOSE_REST_ACTIVE,
            "close_rest_done": False,
            "close_rest_order_id": cr_oid,
        }
    )
    sess["hedge_lifecycle_p1hfg"] = lc
    omap = dict(sess.get("order_map") or {})
    omap[CLOSE_REST_AUTO_LINE_REF] = {
        "order_id": cr_oid,
        "order_link_id": "h:bb600d70:cr-step7",
        "hedge_action": "hedge_close_rest",
        "generation": sess.get("entry_order_link_generation"),
        "trade_generation": TG,
        "live_setup_id": LIVE,
    }
    sess["order_map"] = omap
    sess["hedge_close_25_fill_confirmed"] = True
    sess["hedge_close_25_fill_confirmed_generation"] = TG


def _step7_run_ws_sequence(
    ph2_env,
    monkeypatch,
    *,
    primary_side: str,
    filled_first: bool,
    order_id: str,
):
    from types import SimpleNamespace

    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview

    _message_queue().clear()
    link, meta, _order_row = _bind_productive_rehedge_map(
        ph2_env,
        monkeypatch,
        primary_side=primary_side,
        entry_link_gen=TG - 1,
        order_id=order_id,
    )
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    engine._persist_fills(st)
    sess = _load(ph2_env["iso"])
    _step7_add_close_rest_active(sess, cr_oid=f"cr-{order_id}")
    sess["confirmed_position_snapshot"] = {
        "status": "confirmed",
        "trade_generation": TG,
        "long_qty": meta["long_qty"],
        "short_qty": meta["short_qty"],
        "ledger_revision": st.accounting.ledger_revision,
        "position_revision": "step7-verify",
        "fill_count": st.accounting.fill_count,
    }
    _save(sess, ph2_env["iso"])
    save_preview(
        {
            "symbol": SYM,
            "live_setup_id": LIVE,
            "primary_side": meta["preview_primary"],
            "strategy": {"primary_side": meta["preview_primary"]},
            "action_lines": [
                {
                    "hedge_action": "re_hedge_50",
                    "live_line_ref": "rh1",
                    "trigger_price_exchange": "0.04600",
                    "trigger_direction": "down",
                }
            ],
        },
        root=resolve_live_preview_dir(),
    )
    hedge_pos = [150]

    def _fetch_positions(sym):
        long_sz = meta["long_qty"]
        short_sz = meta["short_qty"]
        if primary_side == "short":
            long_sz = str(hedge_pos[0])
        else:
            short_sz = str(hedge_pos[0])
        return {
            "ok": True,
            "symbol": sym,
            "source": "bybit_position_list",
            "order_writes_disabled": True,
            "long": [{"symbol": sym, "positionIdx": 1, "size": long_sz, "avgPrice": "0.046"}],
            "short": [{"symbol": sym, "positionIdx": 2, "size": short_sz, "avgPrice": "0.046"}],
        }

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _fetch_positions)
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {
            "ok": True,
            "symbol": sym,
            "orders": [
                {
                    "orderId": f"cr-{order_id}",
                    "orderStatus": "Untriggered",
                    "qty": "100",
                    "orderLinkId": "h:bb600d70:cr-step7",
                }
            ],
            "order_writes_disabled": True,
        },
    )
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    order = {
        "topic": "order.linear",
        "data": [
            {
                "symbol": SYM,
                "orderId": order_id,
                "orderLinkId": link,
                "orderStatus": "Filled",
                "cumExecQty": "100",
                "leavesQty": "0",
                "qty": "100",
                "updatedTime": "1700000001000",
                "positionIdx": meta["fill_idx"],
                "side": meta["fill_side"],
            }
        ],
    }
    fills = [
        {
            "topic": "execution.linear",
            "data": [
                _raw(
                    f"step7-{order_id}-{i}",
                    order_id,
                    link,
                    meta["fill_side"],
                    qty,
                    idx=meta["fill_idx"],
                    etime=str(1700000000000 + i),
                )
            ],
        }
        for i, qty in enumerate((40, 60), 1)
    ]
    queue = _message_queue()
    steps = [order, *fills] if filled_first else [*fills, order]
    for msg in steps:
        if msg in fills:
            hedge_pos[0] += int(msg["data"][0]["execQty"])
        queue.append(msg)
        assert _tick_ws_ingest_only().get("ok"), msg.get("topic")
    disk = _load(ph2_env["iso"])
    _, reloaded = _engine(ph2_env)
    assert _ledger_cum(reloaded, order_id) == Decimal("100")
    long_q = Decimal(meta["long_qty"]) if primary_side == "long" else Decimal(str(hedge_pos[0]))
    short_q = Decimal(str(hedge_pos[0])) if primary_side == "long" else Decimal(meta["short_qty"])
    return disk, meta, SimpleNamespace(long_qty=long_q, short_qty=short_q)


def _step7_seed_position_authority(sess: dict, accounting) -> None:
    sess["position_authority"] = {
        "symbol": SYM,
        "live_setup_id": LIVE,
        "trade_generation": TG,
        "current_long_qty": format(accounting.long_qty, "f"),
        "current_short_qty": format(accounting.short_qty, "f"),
        "long_state": "CONFIRMED_ACTIVE",
        "short_state": "CONFIRMED_ACTIVE",
        "freshness": "fresh",
        "data_validity": "confirmed",
        "transport_status": "ok",
    }


def _step7_run_coordinator(ph2_env, monkeypatch, disk: dict, accounting) -> dict:
    from types import SimpleNamespace

    from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
    from research_charts.hlm_live_store_v1 import load_preview

    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    _step7_seed_position_authority(disk, accounting)
    cancel_log: list[dict] = []

    def _cancel(row):
        cancel_log.append(dict(row))
        return {
            "ok": True,
            "cancel_ack": True,
            "terminal_confirmed": True,
            "actual_exchange_writes": 1,
            "terminal": {"ok": True, "terminal_confirmed": True, "cancelled": True},
        }

    preview = load_preview(SYM, LIVE) or {}
    out = process_rehedge_coordination_tick_v1(
        symbol=SYM,
        live_setup_id=LIVE,
        session_doc=disk,
        preview=preview,
        accounting=accounting,
        executor=SimpleNamespace(reconcile_positions=lambda **k: {"ok": True}),
        open_orders=[],
        cancel_close_rest_fn=_cancel,
        submit_qty_amend_fn=lambda body: {"ok": True, "skipped": True, "actual_exchange_writes": 0},
    )
    out["_cancel_log"] = cancel_log
    return out


@pytest.mark.parametrize("primary_side", ["long", "short"])
@pytest.mark.parametrize("filled_first", [False, True])
def test_step7_full_exchange_evidence_coord_close_rest(ph2_env, monkeypatch, primary_side, filled_first):
    from hlm.core.state_machine.snapshot_derive import rehedge_exchange_fill_confirmed
    from research_charts.hlm_hedge_lifecycle_v1 import REHEDGE_FILLED, merge_lifecycle

    order_id = f"rh-step7-{primary_side}-{'of' if filled_first else 'fo'}"
    disk, _meta, acct = _step7_run_ws_sequence(
        ph2_env, monkeypatch, primary_side=primary_side, filled_first=filled_first, order_id=order_id
    )
    lc = merge_lifecycle(disk)
    conf = disk["exchange_lifecycle_confirmations"]["re_hedge_50"]
    assert conf["accounting_complete"] is True
    assert disk["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_FILLED
    assert conf["order_status"] == "Filled"
    assert lc.get("rehedge_state") == REHEDGE_FILLED
    assert rehedge_exchange_fill_confirmed(session_doc=disk, lifecycle=lc)
    cycle_gen_before = int(lc.get("rehedge_cycle_gen") or 0)
    coord = _step7_run_coordinator(ph2_env, monkeypatch, disk, acct)
    cr = coord.get("close_rest_cancel") or {}
    assert int(cr.get("actual_exchange_writes") or 0) > 0
    assert bool((cr.get("cancel_results") or [{}])[0].get("terminal_confirmed"))
    assert int(merge_lifecycle(disk).get("rehedge_cycle_gen") or 0) == cycle_gen_before + 1


def test_step7_no_cancel_on_incomplete_booking(ph2_env, monkeypatch):
    from types import SimpleNamespace

    from hlm.core.state_machine.snapshot_derive import rehedge_exchange_fill_confirmed
    from research_charts.hlm_hedge_lifecycle_v1 import merge_lifecycle
    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue

    order_id = "rh-step7-partial"
    _message_queue().clear()
    link, meta, _ = _bind_productive_rehedge_map(
        ph2_env, monkeypatch, primary_side="long", entry_link_gen=TG - 1, order_id=order_id
    )
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    engine._persist_fills(st)
    sess = _load(ph2_env["iso"])
    _step7_add_close_rest_active(sess)
    _save(sess, ph2_env["iso"])
    partial = {
        "topic": "execution.linear",
        "data": [_raw("step7-partial-1", order_id, link, meta["fill_side"], 40, idx=meta["fill_idx"])],
    }
    _message_queue().append(partial)
    assert _tick_ws_ingest_only().get("ok")
    disk = _load(ph2_env["iso"])
    lc = merge_lifecycle(disk)
    assert not rehedge_exchange_fill_confirmed(session_doc=disk, lifecycle=lc)
    coord = _step7_run_coordinator(
        ph2_env,
        monkeypatch,
        disk,
        SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("290")),
    )
    cr = coord.get("close_rest_cancel") or {}
    assert int(cr.get("actual_exchange_writes") or 0) == 0
    assert coord.get("_cancel_log") == []


def test_step7_no_cancel_stale_order_identity(ph2_env, monkeypatch):
    from types import SimpleNamespace

    from research_charts.hlm_live_real_store_v1 import mutate_real_session
    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue

    order_id = "rh-step7-stale"
    link, meta, _ = _bind_productive_rehedge_map(
        ph2_env, monkeypatch, primary_side="long", entry_link_gen=TG - 1, order_id=order_id
    )
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    engine._persist_fills(st)
    sess = _load(ph2_env["iso"])
    _step7_add_close_rest_active(sess)
    _save(sess, ph2_env["iso"])
    order = {
        "topic": "order.linear",
        "data": [
            {
                "symbol": SYM,
                "orderId": order_id,
                "orderLinkId": link,
                "orderStatus": "Filled",
                "cumExecQty": "100",
                "updatedTime": "1700000001000",
                "positionIdx": meta["fill_idx"],
                "side": meta["fill_side"],
            }
        ],
    }
    _message_queue().clear()
    for msg in (
        {
            "topic": "execution.linear",
            "data": [_raw("step7-stale-a", order_id, link, meta["fill_side"], 40, idx=meta["fill_idx"], etime="1")],
        },
        {
            "topic": "execution.linear",
            "data": [_raw("step7-stale-b", order_id, link, meta["fill_side"], 60, idx=meta["fill_idx"], etime="2")],
        },
        order,
    ):
        _message_queue().append(msg)
        assert _tick_ws_ingest_only().get("ok")
    disk = _load(ph2_env["iso"])
    assert disk["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is True
    new_link = setup_order_link_id(SETUP, "re-hedge-50", generation=TG + 1)

    def replace(doc):
        doc["hedge_lifecycle_p1hfg"].update(
            rehedge_order_id="rh-oid-repl",
            rehedge_order_link_id=new_link,
            rehedge_state="REHEDGE_ACTIVE",
        )
        doc["order_map"]["rh1"].update(order_id="rh-oid-repl", order_link_id=new_link, is_filled=False)

    mutate_real_session(SYM, LIVE, replace, root=ph2_env["iso"]["real_exec"])
    _message_queue().clear()
    _message_queue().append(
        {
            "topic": "execution.linear",
            "data": [_raw("step7-stale-repl", "rh-oid-repl", new_link, meta["fill_side"], 10, etime="3")],
        }
    )
    assert _tick_ws_ingest_only().get("ok")
    disk2 = _load(ph2_env["iso"])
    conf2 = (disk2.get("exchange_lifecycle_confirmations") or {}).get("re_hedge_50") or {}
    assert conf2.get("order_id") == "rh-oid-repl"
    assert conf2.get("accounting_complete") is False
    coord = _step7_run_coordinator(
        ph2_env,
        monkeypatch,
        disk2,
        SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("360")),
    )
    assert int((coord.get("close_rest_cancel") or {}).get("actual_exchange_writes") or 0) == 0


def test_step7_no_cancel_when_order_cum_exceeds_ledger(ph2_env, monkeypatch):
    from types import SimpleNamespace

    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue

    order_id = "rh-step7-cum120"
    link, meta, _ = _bind_productive_rehedge_map(
        ph2_env, monkeypatch, primary_side="long", entry_link_gen=TG - 1, order_id=order_id
    )
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    engine._persist_fills(st)
    sess = _load(ph2_env["iso"])
    _step7_add_close_rest_active(sess)
    _save(sess, ph2_env["iso"])
    _message_queue().clear()
    for msg in (
        {
            "topic": "execution.linear",
            "data": [_raw("step7-cum-a", order_id, link, meta["fill_side"], 40, idx=meta["fill_idx"], etime="1")],
        },
        {
            "topic": "execution.linear",
            "data": [_raw("step7-cum-b", order_id, link, meta["fill_side"], 60, idx=meta["fill_idx"], etime="2")],
        },
        {
            "topic": "order.linear",
            "data": [
                {
                    "symbol": SYM,
                    "orderId": order_id,
                    "orderLinkId": link,
                    "orderStatus": "Filled",
                    "cumExecQty": "120",
                    "leavesQty": "0",
                    "qty": "100",
                    "updatedTime": "1700000001000",
                    "positionIdx": meta["fill_idx"],
                    "side": meta["fill_side"],
                }
            ],
        },
    ):
        _message_queue().append(msg)
        assert _tick_ws_ingest_only().get("ok")
    disk = _load(ph2_env["iso"])
    _, reloaded = _engine(ph2_env)
    assert _ledger_cum(reloaded, order_id) == Decimal("100")
    conf = disk["exchange_lifecycle_confirmations"]["re_hedge_50"]
    assert conf.get("accounting_complete") is False
    coord = _step7_run_coordinator(
        ph2_env,
        monkeypatch,
        disk,
        SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("360")),
    )
    assert int((coord.get("close_rest_cancel") or {}).get("actual_exchange_writes") or 0) == 0


# --------------------------------------------------------------------- R3
class _FakeOM:
    def __init__(self, rows):
        self._rows = rows

    def fetch_execution_list_result(self, symbol=None, order_id=None, cursor=None, limit=100):
        return {"ok": True, "list": list(self._rows)}


class _Ex:
    def __init__(self, om):
        self._om = om


def _r3_setup(ph2_env, *, cum="100"):
    from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests

    iso = ph2_env["iso"]
    sess = _session(order_map={"ll-tp": {"order_id": "oid-x", "order_link_id": "ll-tp",
                                         "hedge_action": "hedge_close_25", "partial_tp_qty": "100",
                                         "trade_generation": TG, "live_setup_id": LIVE},
                               "ll-h": {"order_id": "hedge-oid", "order_link_id": "h:bb600d70:d13c7aa6:g60",
                                        "hedge_action": "hedge_open_50"}})
    _save(sess, iso)
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    clear_recovery_cooldown_for_tests()
    obs = {"order_id": "oid-x", "order_link_id": "ll-tp", "order_status": "Filled",
           "cum_exec_qty": cum, "position_idx": 2, "side": "Buy"}
    return sess, engine, st, obs


def _recover(engine, st, sess, obs, rows):
    from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
        clear_recovery_cooldown_for_tests,
        recover_owned_order_executions,
    )

    clear_recovery_cooldown_for_tests()
    return recover_owned_order_executions(
        engine, st, symbol=SYM, session_doc=sess, observation=dict(obs),
        executor=_Ex(_FakeOM(rows)), ownership={"ownership": "owned"})


def test_r3_rest_missing_id_requires_unambiguous_binding(ph2_env):
    sess, engine, st, obs = _r3_setup(ph2_env)
    row = _raw("rec-e1", "oid-x", "ll-tp", "Buy", "100", idx=2)
    del row["orderId"]  # row carries its own unambiguous orderLinkId binding
    unproved = dict(sess, order_map={
        "ll-tp": {"order_id": "oid-x", "order_link_id": "ll-tp", "hedge_action": "hedge_close_25"}
    })
    for candidate in (row, dict(row, orderId="oid-x")):
        rec = _recover(engine, st, unproved, obs, [candidate])
        assert not rec["recovered"], rec
        assert _ledger_cum(st, "oid-x") == 0

    rec = _recover(engine, st, sess, obs, [row])
    assert rec.get("recovered") is True, rec
    assert rec["applied"] and rec["applied"][0].get("order_id") == "oid-x"
    assert _ledger_cum(st, "oid-x") == Decimal("100")


def test_r3_rest_conflicting_id_is_not_booked_or_relabelled(ph2_env):
    sess, engine, st, obs = _r3_setup(ph2_env)
    conflicting = _raw("rec-e1", "oid-y", "ll-tp", "Buy", "100", idx=2)  # same session/link, foreign order
    no_link = _raw("rec-e2", "oid-x", "ll-tp", "Buy", "100", idx=2, etime="2")
    del no_link["orderId"], no_link["orderLinkId"]  # side/idx alone prove nothing
    wrong_link = _raw("rec-e3", "oid-x", "different-link", "Buy", "100", idx=2)
    rec = _recover(engine, st, sess, obs, [conflicting, no_link, wrong_link])
    assert _ledger_cum(st, "oid-x") == Decimal("0")
    assert _ledger_cum(st, "oid-y") == Decimal("0")
    assert not rec.get("applied")
    assert rec.get("recovered") is not True
    assert (rec.get("deficit_after") or {}).get("needs_recovery") is True


def test_r3_partial_recovery_forwards_pairs_with_deficit_open(ph2_env, monkeypatch):
    from research_charts.hlm_central_post_fill_reconcile_v1 import collect_newly_applied_execution_applies
    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue, process_real_worker_tick

    sess, engine, st, obs = _r3_setup(ph2_env, cum="100")
    from hlm.execution.order_ownership import setup_order_link_id as _setup_link

    LINK = _setup_link(SETUP, "hedge-close-25", generation=TG)
    disk = _load(ph2_env["iso"])
    disk["order_map"]["ll-tp"] = {**disk["order_map"]["ll-tp"], "order_link_id": LINK}
    disk["hedge_lifecycle_p1hfg"]["tp_order_id"] = "oid-x"
    disk["confirmed_position_snapshot"] = {
        "status": "confirmed", "trade_generation": TG,
        "long_qty": "500", "short_qty": "250",
        "ledger_revision": st.accounting.ledger_revision,
        "position_revision": "ph2-r3-pos-rev", "fill_count": st.accounting.fill_count,
    }
    _save(disk, ph2_env["iso"])
    # Authoritative order observation enters through the productive WS queue;
    # the tick itself performs REST recovery (transport OM below) and handoff.
    q = _message_queue()
    q.clear()
    q.append({
        "topic": "order.linear",
        "data": [{"symbol": SYM, "orderId": "oid-x", "orderLinkId": LINK,
                  "orderStatus": "Filled", "cumExecQty": "100",
                  "updatedTime": "1700000001000", "positionIdx": 2, "side": "Buy"}],
    })

    def _pos(sym):
        return {"ok": True, "symbol": sym,
                "long": [{"symbol": sym, "positionIdx": 1, "size": "500", "avgPrice": "0.046"}],
                "short": [{"symbol": sym, "positionIdx": 2, "size": "150", "avgPrice": "0.046"}],
                "source": "bybit_position_list", "order_writes_disabled": True}

    def _oo(sym):
        return {"ok": True, "symbol": sym, "orders": [], "order_writes_disabled": True}

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _oo)
    from research_charts.hlm_live_store_v1 import save_preview, resolve_live_preview_dir

    save_preview({"symbol": SYM, "live_setup_id": LIVE, "primary_side": "long",
                  "strategy": {"primary_side": "long"},
                  "action_lines": [{"hedge_action": "hedge_close_25", "live_line_ref": "ll-tp",
                                    "trigger_price_exchange": "0.04500", "trigger_direction": "down"}]},
                 root=resolve_live_preview_dir())
    tick = process_real_worker_tick(
        symbol=SYM, live_setup_id=LIVE, setup_id=LIVE,
        executor=_Ex(_FakeOM([_raw("rec-e1", "oid-x", LINK, "Buy", "40", idx=2)])),
        observe_only=False, ws_ingest_only=True)
    q.clear()
    results = tick.get("worker_results") or []
    pairs = collect_newly_applied_execution_applies(results)
    assert ("rec-e1", "oid-x") in pairs, results
    _e_check, _st_check = _engine(ph2_env)
    assert _ledger_cum(_st_check, "oid-x") == Decimal("40")


def test_r3_redelivery_after_reload_is_idempotent(ph2_env):
    sess, engine, st, obs = _r3_setup(ph2_env, cum="100")
    row = _raw("rec-e1", "oid-x", "ll-tp", "Buy", "40", idx=2)
    rec1 = _recover(engine, st, sess, obs, [row])
    assert rec1.get("recovered") is True
    assert _ledger_cum(st, "oid-x") == Decimal("40")
    engine._persist_fills(st)

    # Fresh engine reloads the unchanged persisted ledger; the same REST row is
    # fetched again while the deficit (60) is still open -> dedupe, no rebooking.
    engine2, st2 = _engine(ph2_env)
    assert _ledger_cum(st2, "oid-x") == Decimal("40")
    rec2 = _recover(engine2, st2, sess, obs, [row])
    assert _ledger_cum(st2, "oid-x") == Decimal("40")
    assert not [a for a in (rec2.get("applied") or []) if a.get("apply_status") == "applied"]
    assert rec2.get("recovered") is not True


# --------------------------------------------------------------------- R5
class _OM:
    def __init__(self):
        self.market_closes = []
        self.qty_short = "500"
        self.qty_long = "250"
        self.execution_rows = []

    def fetch_execution_list_result(self, symbol=None, order_id=None, cursor=None, limit=100):
        return {"ok": True, "list": list(self.execution_rows)}

    def place_reduce_market_order(self, *, symbol, side, qty, position_idx, order_link_id=None):
        self.market_closes.append({"side": side, "qty": str(qty), "positionIdx": int(position_idx),
                                   "orderLinkId": order_link_id, "reduceOnly": True})
        return {"retCode": 0, "retMsg": "OK",
                "result": {"orderId": f"mock-{len(self.market_closes)}", "orderLinkId": order_link_id}}

    def _post(self, path, body, timeout=10):
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_positions(self, symbol, category="linear"):
        return [{"info": {"symbol": SYM, "positionIdx": 2, "size": self.qty_short, "avgPrice": "0.046", "side": "Sell"}},
                {"info": {"symbol": SYM, "positionIdx": 1, "size": self.qty_long, "avgPrice": "0.046", "side": "Buy"}}]

    def fetch_positions_direct(self, symbol, timeout=5):
        return self.fetch_positions(symbol)

    def fetch_open_orders(self, symbol, category="linear"):
        return []

    def fetch_open_orders_direct(self, symbol, order_filter="Order", timeout=5):
        return []

    def set_full_position_trading_stop(self, *, symbol, position_idx, take_profit=None, stop_loss=None,
                                       trigger_by="LastPrice"):
        return self._post("/v5/position/trading-stop", "{}", 10)


def _r5_session(*, gen=8):
    from research_charts.hlm_position_authority_v1 import ingest_rest_reconcile
    from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import with_positions_read_for_tests

    rec = with_positions_read_for_tests({"ok": True, "positions": {"ok": True,
        "long": [{"info": {"symbol": SYM, "positionIdx": 1, "size": "250", "avgPrice": "0.046", "side": "Buy"}}],
        "short": []}})
    pa = ingest_rest_reconcile(symbol=SYM, live_setup_id=R5_LIVE, trade_generation=gen, reconcile=rec)

    def row(leg, px, idx):
        return {"leg": leg, "exchange_confirmed_price": px, "confirmed_price": px,
                "confirmation_status": "exchange_confirmed", "ws_confirmed": True,
                "position_idx": idx, "trade_generation": gen, "live_setup_id": R5_LIVE,
                "order_id": f"b-{leg}-order", "native_order_bound": True, "native_exit_bind_pending": False}

    return {
        "symbol": SYM, "live_setup_id": R5_LIVE, "primary_side": "short", "trade_generation": gen,
        "real_session_active": True, "dynamic_exits_armed": True,
        "position_authority": pa,
        "confirmed_position_snapshot": {"status": "confirmed", "trade_generation": gen,
                                        "long_qty": "250", "short_qty": "0",
                                        "ledger_revision": "r5-rev", "position_revision": "r5-pos", "fill_count": 8},
        "hedge_lifecycle_p1hfg": {"schema": "p1hfg_v1", "hedge_state": "HEDGE_FILLED",
                                  "hedge_cum_filled_qty": "250", "first_tp_done": True},
        "exit_legs": {"short_tp": row("short_tp", "0.04550", 2), "long_sl": row("long_sl", "0.04530", 1)},
        "order_map": {},
    }


def _r5_setup(ph2_env, monkeypatch, *, book_tp_qty=None, reduction_qty=None, reduction_oid=None,
              reduction_bound=True, include_open=True, split_open=False):
    from research_charts.hlm_live_real_worker_bridge_v1 import get_engine
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts import hlm_setup_registry_v1 as reg

    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    reg._save({SYM: R5_SETUP})

    session = _r5_session()
    if reduction_bound and reduction_oid:
        session["order_map"]["ll-red"] = {"order_id": reduction_oid, "order_link_id": "ll-red",
                                          "hedge_action": "hedge_close_25",
                                          "trade_generation": 8, "live_setup_id": R5_LIVE}
    save_real_session(session, root=ph2_env["iso"]["real_exec"])
    engine = get_engine(symbol=SYM, setup_id=R5_LIVE)
    st = engine.ensure_setup(SYM, R5_SETUP)
    assert not st.fills
    if include_open:
        if split_open:
            _apply_raw(engine, st, _raw("e-open-1", "b-open-order-1", "h:bb600d70:93a63ce0:g1", "Sell", "300", idx=2), "MAIN_SHORT_OPEN")
            _apply_raw(engine, st, _raw("e-open-2", "b-open-order-2", "h:bb600d70:93a63ce1:g1", "Sell", "200", idx=2, etime="1"), "MAIN_SHORT_OPEN")
        else:
            _apply_raw(engine, st, _raw("e-open", "b-open-order", "h:bb600d70:93a63ce0:g1", "Sell", "500", idx=2), "MAIN_SHORT_OPEN")
    _apply_raw(engine, st, _raw("e-hedge", "b-hedge-order", "h:bb600d70:d13c7aa6:g1", "Buy", "250", idx=1, etime="0"), "HEDGE_OPEN_50")
    if reduction_qty:
        _apply_raw(engine, st, _raw("e-red", reduction_oid, "ll-red", "Buy", str(reduction_qty), idx=2, etime="2"), "HEDGE_CLOSE_25")
    if book_tp_qty:
        _apply_raw(engine, st, _raw("e-tp", R5_BOUND_OID, "ll-tp", "Buy", str(book_tp_qty), idx=2, etime="3"), "MAIN_SHORT_CLOSE")
    engine._persist_fills(st)
    return engine, st, session


def _r5_closure(session, st, pairs, om=None, ledger_fills=None):
    from research_charts.hlm_live_full_trade_closure_v1 import process_full_trade_be_closure_tick
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor

    om = om or _OM()
    out = process_full_trade_be_closure_tick(
        symbol=SYM, live_setup_id=R5_LIVE, setup_id=R5_SETUP, session_doc=session, ledger=st.accounting,
        executor=HlmLiveRealExecutor(order_manager=om), preview={"primary_side": "short", "live_setup_id": R5_LIVE},
        open_orders=[], open_orders_snapshot_ok=True,
        applied_execution_ids=[e for e, _ in (pairs or [])],
        applied_fill_orders=pairs, ledger_fills=ledger_fills)
    return out, om


def _r5_ledger_path(ph2_env):
    return ph2_env["worker_dir"] / f"ledger_{R5_SETUP}.json"


def _assert_no_dl007(out, om):
    assert ((out.get("dl007_plan") or {}).get("status")) != "ARMED", out.get("dl007_plan")
    assert om.market_closes == []


def test_r5_missing_ledger_does_not_confirm_exit(ph2_env, monkeypatch):
    _engine_r5, st, session = _r5_setup(ph2_env, monkeypatch, book_tp_qty=500)
    assert _r5_ledger_path(ph2_env).is_file()
    _r5_ledger_path(ph2_env).unlink()
    out, om = _r5_closure(session, st, [("e-tp", R5_BOUND_OID)])
    assert out.get("primary_tp_evidence") == "ledger_unavailable"
    _assert_no_dl007(out, om)


def test_r5_corrupt_ledger_does_not_confirm_exit(ph2_env, monkeypatch):
    _engine_r5, st, session = _r5_setup(ph2_env, monkeypatch, book_tp_qty=500)
    _r5_ledger_path(ph2_env).write_text("{broken-json", encoding="utf-8")
    out, om = _r5_closure(session, st, [("e-tp", R5_BOUND_OID)])
    assert out.get("primary_tp_evidence") == "ledger_unavailable"
    _assert_no_dl007(out, om)


def test_r5_unknown_primary_quantity_does_not_confirm_exit(ph2_env, monkeypatch):
    _engine_r5, st, session = _r5_setup(ph2_env, monkeypatch, book_tp_qty=500)
    # Incomplete evidence: the real fills are unchanged on disk.
    incomplete = [f for f in st.fills if f.action != "MAIN_SHORT_OPEN"]
    out, om = _r5_closure(session, st, [("e-tp", R5_BOUND_OID)], ledger_fills=incomplete)
    assert out.get("primary_tp_evidence") == "primary_quantity_unproven"
    _assert_no_dl007(out, om)


def test_r5_split_primary_open_excludes_hedge_quantity(ph2_env, monkeypatch):
    _engine_r5, st, session = _r5_setup(ph2_env, monkeypatch, book_tp_qty=500, split_open=True)
    out, om = _r5_closure(session, st, [("e-tp", R5_BOUND_OID)])
    assert out.get("primary_tp_evidence") == "booked_leg_fill", out
    assert ((out.get("dl007_plan") or {}).get("status")) == "ARMED"
    assert len(om.market_closes) == 1


def test_r5_owned_primary_reduction_counts_but_foreign_reduction_does_not(ph2_env, monkeypatch):
    _e1, st1, s1 = _r5_setup(ph2_env, monkeypatch, book_tp_qty=250, reduction_qty=250,
                             reduction_oid="owned-reduction-order", reduction_bound=True)
    out1, om1 = _r5_closure(s1, st1, [("e-tp", R5_BOUND_OID)])
    assert out1.get("primary_tp_evidence") == "booked_leg_fill", out1

    # Fully executed historical reduction of the same generation remains
    # countable with a booked fill, even if its binding row is archived.
    s1["order_map"]["ll-red"]["status"] = "archived"
    out1b, _om1b = _r5_closure(s1, st1, [("e-tp", R5_BOUND_OID)])
    assert out1b.get("primary_tp_evidence") == "booked_leg_fill", out1b

    s2 = dict(s1, order_map={"ll-red": {"order_id": "owned-reduction-order", "status": "archived"}})
    out2, om2 = _r5_closure(s2, st1, [("e-tp", R5_BOUND_OID)])
    assert out2.get("primary_tp_evidence") == "partial_leg_fill", out2
    _assert_no_dl007(out2, om2)

    # Generation-foreign archived binding must not count toward the required quantity.
    s2["order_map"]["ll-red"].update(
        trade_generation=7, live_setup_id=R5_LIVE, hedge_action="hedge_close_25"
    )
    out3, om3 = _r5_closure(s2, st1, [("e-tp", R5_BOUND_OID)])
    assert out3.get("primary_tp_evidence") == "partial_leg_fill", out3
    _assert_no_dl007(out3, om3)


def test_r5_partial_exit_does_not_dispatch_dl007(ph2_env, monkeypatch):
    order_id = "partial-short-tp-order"
    tick, om = _r5_rest_worker(ph2_env, monkeypatch, order_id=order_id, exit_qty=250, archived_reduction=True)
    _assert_r5_rest_handoff(tick(), order_id)
    assert om.market_closes == []


def _r5_rest_worker(ph2_env, monkeypatch, *, order_id, exit_qty, archived_reduction=False):
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
    from research_charts.hlm_live_real_store_v1 import mutate_real_session
    from research_charts.hlm_live_real_worker_bridge_v1 import _message_queue, process_real_worker_tick
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview

    _r5_setup(ph2_env, monkeypatch, reduction_qty=250 if archived_reduction else None,
              reduction_oid="prior-reduction", reduction_bound=False)
    def configure_bindings(doc):
        doc["exit_legs"]["short_tp"]["order_id"] = order_id
        if archived_reduction:
            doc["order_map"]["legacy"] = {"order_id": "prior-reduction", "status": "archived"}
    mutate_real_session(SYM, R5_LIVE, configure_bindings)
    save_preview({"symbol": SYM, "live_setup_id": R5_LIVE, "primary_side": "short",
                  "strategy": {"primary_side": "short"}, "action_lines": []},
                 root=resolve_live_preview_dir())
    om = _OM()
    om.qty_short = "0"
    om.execution_rows = [_raw("e-tp", order_id, "", "Buy", exit_qty, idx=2, etime="1700000000000")]
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", lambda sym: {
        "ok": True, "symbol": sym, "source": "bybit_position_list", "order_writes_disabled": True,
        "long": [{"symbol": sym, "positionIdx": 1, "size": "250", "avgPrice": "0.046"}],
        "short": [{"symbol": sym, "positionIdx": 2, "size": "0", "avgPrice": "0.046"}],
    })
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
                        lambda sym: {"ok": True, "symbol": sym, "orders": [], "order_writes_disabled": True})
    queue = _message_queue()
    assert not queue
    queue.append({
        "topic": "order.linear",
        "data": [{"symbol": SYM, "orderId": order_id,
                  "orderStatus": "Filled", "cumExecQty": str(exit_qty),
                  "updatedTime": "1700000001000", "positionIdx": 2, "side": "Buy"}],
    })
    executor = HlmLiveRealExecutor(order_manager=om)

    def tick():
        return process_real_worker_tick(symbol=SYM, live_setup_id=R5_LIVE, setup_id=R5_LIVE,
                                        executor=executor, observe_only=False)

    return tick, om


def _assert_r5_rest_handoff(result, order_id):
    assert result.get("ok"), result
    assert any(r.get("source") == "rest_execution_recovery" and r.get("exec_id") == "e-tp"
               and r.get("order_id") == order_id for r in result.get("worker_results", [])), result


def test_r5_authoritative_full_exit_dispatches_only_hedge_remainder(ph2_env, monkeypatch):
    tick, om = _r5_rest_worker(ph2_env, monkeypatch, order_id=R5_BOUND_OID, exit_qty=500)
    result = tick()
    _assert_r5_rest_handoff(result, R5_BOUND_OID)
    assert len(om.market_closes) == 1, result
    close = om.market_closes[0]
    assert Decimal(str(close["qty"])) == Decimal("250")
    assert int(close["positionIdx"]) == 1 and close["side"] == "Sell" and close["reduceOnly"] is True
    tick()
    assert len(om.market_closes) == 1


# --------------------------------------------------------------------- R1
def _r1_setup(ph2_env, monkeypatch):
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import _mark_lifecycle_write_pending
    from research_charts.hlm_live_store_v1 import save_preview, resolve_live_preview_dir
    from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25

    iso = ph2_env["iso"]
    sess = _tp_session()
    sess["order_map"] = {"ll-tp": sess["order_map"]["ll-tp"], "ll-h": sess["order_map"]["ll-h"]}
    _save(sess, iso)
    engine, st = _engine(ph2_env)
    _seed_opens(engine, st)
    _apply_raw(engine, st, _raw("tp-exec-1", "oid-a", "ll-a", "Buy", "125"), HEDGE_CLOSE_25)
    engine._persist_fills(st)
    assert _ledger_cum(st, "oid-a") == Decimal("125")

    sess2 = _load(iso)
    _mark_lifecycle_write_pending(sess2, "hedge_close_25")
    sess2["confirmed_position_snapshot"] = {
        "status": "confirmed", "trade_generation": TG,
        "long_qty": "400", "short_qty": "125",
        "ledger_revision": st.accounting.ledger_revision,
        "position_revision": "ph2-pos-rev", "fill_count": st.accounting.fill_count,
    }
    _save(sess2, iso)
    save_preview({"symbol": SYM, "live_setup_id": LIVE, "primary_side": "long",
                  "strategy": {"primary_side": "long"},
                  "action_lines": [{"hedge_action": "hedge_close_25", "live_line_ref": "ll-tp",
                                    "trigger_price_exchange": "0.04500", "trigger_direction": "down"}]},
                 root=resolve_live_preview_dir())

    def _pos(sym):
        return {"ok": True, "symbol": sym,
                "long": [{"symbol": sym, "positionIdx": 1, "size": "400", "avgPrice": "0.046"}],
                "short": [{"symbol": sym, "positionIdx": 2, "size": "125", "avgPrice": "0.046"}],
                "source": "bybit_position_list", "order_writes_disabled": True}

    def _oo(sym):
        return {"ok": True, "symbol": sym, "orders": [], "order_writes_disabled": True}

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _oo)
    return engine, st


def _tick_ws_ingest_only(*, full=False):
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick

    return process_real_worker_tick(symbol=SYM, live_setup_id=LIVE, setup_id=LIVE,
                                    executor=type("E", (), {})(), observe_only=False,
                                    ws_ingest_only=not full)


def test_r1_ws_ingest_only_persists_last_pending_removal_after_reload(ph2_env, monkeypatch):
    _r1_setup(ph2_env, monkeypatch)
    iso = ph2_env["iso"]
    assert (_load(iso).get("execution_accounting_pending") or {}).get("hedge_close_25") is True

    tick = _tick_ws_ingest_only()
    assert tick.get("ws_ingest_only") is True

    reloaded = _load(iso)
    assert "execution_accounting_pending" not in reloaded
    elc = (reloaded.get("exchange_lifecycle_confirmations") or {}).get("hedge_close_25") or {}
    assert elc.get("accounting_complete") is True
    assert reloaded.get("hedge_close_25_fill_confirmed") is True


def test_r1_pending_persist_preserves_concurrent_foreign_entry(ph2_env, monkeypatch):
    _r1_setup(ph2_env, monkeypatch)
    iso = ph2_env["iso"]
    import research_charts.hlm_order_exchange_lifecycle_integration_v1 as _lifomod
    from research_charts.hlm_live_real_store_v1 import mutate_real_session

    orig = _lifomod.apply_worker_applied_fill_exchange_lifecycle

    def _spy(sess_doc, *, fills, applied_execution_ids, applied_fill_orders=None):
        out = orig(sess_doc, fills=fills, applied_execution_ids=applied_execution_ids,
                   applied_fill_orders=applied_fill_orders)
        assert out
        def append_pending(doc):
            doc["execution_accounting_pending"]["re_hedge_50"] = True
        mutate_real_session(SYM, LIVE, append_pending)
        return out

    monkeypatch.setattr(_lifomod, "apply_worker_applied_fill_exchange_lifecycle", _spy)
    _tick_ws_ingest_only()

    reloaded = _load(iso)
    assert reloaded.get("execution_accounting_pending") == {"re_hedge_50": True}


def test_r1_pending_persist_cannot_clear_replacement_generation(ph2_env, monkeypatch):
    _r1_setup(ph2_env, monkeypatch)
    iso = ph2_env["iso"]
    import research_charts.hlm_order_exchange_lifecycle_integration_v1 as _lifomod
    from research_charts.hlm_live_real_store_v1 import mutate_real_session

    orig = _lifomod.apply_worker_applied_fill_exchange_lifecycle

    def _spy(sess_doc, *, fills, applied_execution_ids, applied_fill_orders=None):
        out = orig(sess_doc, fills=fills, applied_execution_ids=applied_execution_ids,
                   applied_fill_orders=applied_fill_orders)
        assert out
        def replace_generation(doc):
            doc["trade_generation"] = TG + 1
            doc["execution_accounting_pending"] = {"hedge_close_25": True}
            doc["exchange_lifecycle_confirmations"] = {"hedge_close_25": {"trade_generation": TG + 1}}
        mutate_real_session(SYM, LIVE, replace_generation)
        return out

    monkeypatch.setattr(_lifomod, "apply_worker_applied_fill_exchange_lifecycle", _spy)
    _tick_ws_ingest_only()

    reloaded = _load(iso)
    assert reloaded.get("trade_generation") == TG + 1
    assert (reloaded.get("execution_accounting_pending") or {}).get("hedge_close_25") is True

    # Distinct stores: exercise both full-tick and ingest-only persistence.
    for full in (False, True):
        with monkeypatch.context() as mp:
            isolated = ph2_env_fixture(ph2_env["worker_dir"].parent / f"r1-{full}", mp)
            try:
                ctx = next(isolated)
                _r1_setup(ctx, mp)
                replacement = {"order_id": "replacement-same-gen", "trade_generation": TG,
                               "accounting_complete": False}

                def replace_in_flight(*args, **kwargs):
                    out = orig(*args, **kwargs)
                    assert out
                    def replace(doc):
                        doc["order_map"]["ll-tp"]["order_id"] = replacement["order_id"]
                        doc.setdefault("exchange_lifecycle_confirmations", {})["hedge_close_25"] = replacement
                        doc["execution_accounting_pending"]["hedge_close_25"] = True
                        doc["hedge_close_25_fill_confirmed"] = False
                        doc.pop("hedge_close_25_fill_confirmed_generation", None)
                    mutate_real_session(SYM, LIVE, replace)
                    return out

                mp.setattr(_lifomod, "apply_worker_applied_fill_exchange_lifecycle", replace_in_flight)
                assert _tick_ws_ingest_only(full=full).get("ok")
                disk = _load(ctx["iso"])
                assert disk["order_map"]["ll-tp"]["order_id"] == replacement["order_id"]
                assert disk["exchange_lifecycle_confirmations"]["hedge_close_25"] == replacement
                assert disk["execution_accounting_pending"]["hedge_close_25"] is True
                assert disk["hedge_close_25_fill_confirmed"] is False
                assert "hedge_close_25_fill_confirmed_generation" not in disk
            finally:
                isolated.close()
