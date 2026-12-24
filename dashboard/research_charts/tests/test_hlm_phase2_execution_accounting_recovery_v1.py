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

SYM = "DOGEUSDT"
SETUP = "hlm-dogeusdt-baee881d"
LIVE = "hlm-dogeusdt-baee881d-live"
TG = 60

R5_SETUP = "hlm-short-dbe"
R5_LIVE = "hlm-short-dbe-live"
R5_BOUND_OID = "b-short_tp-order"


@pytest.fixture
def ph2_env(tmp_path, monkeypatch):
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
                  "partial_tp_qty": "125"},
        "ll-tp2": {"order_id": "oid-b", "order_link_id": "ll-b", "hedge_action": "hedge_close_25",
                   "partial_tp_qty": "125"},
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


def _order_ws_filled(sess, *, oid="rh-oid", link="rh-link", cum="100"):
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
        apply_owned_order_exchange_lifecycle,
    )
    from research_charts.hlm_setup_actions_v1 import RE_HEDGE_50

    return apply_owned_order_exchange_lifecycle(
        sess,
        ownership={"ownership": "owned", "action": RE_HEDGE_50, "live_line_ref": "rh1"},
        observation={"order_id": oid, "order_link_id": link, "order_status": "Filled",
                     "cum_exec_qty": cum, "is_filled": True, "source": "order_ws"},
    )


def test_r2_rehedge_40_60_waits_for_current_filled_observation(ph2_env):
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
        apply_worker_applied_fill_exchange_lifecycle,
    )
    from research_charts.hlm_setup_actions_v1 import RE_HEDGE_50

    iso = ph2_env["iso"]
    sess = _rh_session()
    _save(sess, iso)
    engine, st = _engine(ph2_env)

    _apply_raw(engine, st, _raw("rh-exec-1", "rh-oid", "rh-link", "Sell", "40"), RE_HEDGE_50)
    engine._persist_fills(st)
    out1 = apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=list(st.fills), applied_execution_ids=["rh-exec-1"],
        applied_fill_orders=[("rh-exec-1", "rh-oid")])
    assert out1 and out1[0].get("order_status") == "PartiallyFilled"
    assert sess["hedge_lifecycle_p1hfg"].get("rehedge_state") != "REHEDGE_FILLED"
    assert (sess["order_map"]["rh1"]).get("is_filled") is not True
    # No premature completion while the authoritative Filled quantity is open.
    assert (sess.get("execution_accounting_pending") or {}).get("re_hedge_50") is True
    assert (sess["exchange_lifecycle_confirmations"]["re_hedge_50"]).get("accounting_complete") is False

    # Authoritative order-WS Filled (cum 100) alone must not complete the transition.
    _order_ws_filled(sess, cum="100")
    assert sess["hedge_lifecycle_p1hfg"].get("rehedge_state") != "REHEDGE_FILLED"

    _apply_raw(engine, st, _raw("rh-exec-2", "rh-oid", "rh-link", "Sell", "60", etime="2"), RE_HEDGE_50)
    engine._persist_fills(st)
    out2 = apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=list(st.fills), applied_execution_ids=["rh-exec-2"],
        applied_fill_orders=[("rh-exec-2", "rh-oid")])
    assert out2 and out2[0].get("order_status") == "Filled"
    assert sess["hedge_lifecycle_p1hfg"].get("rehedge_state") == "REHEDGE_FILLED"
    assert "execution_accounting_pending" not in sess

    # Reverse order: both fills booked first, authoritative Filled arrives late
    # without any new execution event -> existing pending path completes it.
    sess_b = _rh_session()
    _save(sess_b, iso)
    engine_b, st_b = _engine(ph2_env)
    from research_charts.hlm_setup_ledger_v1 import replay_ledger as _replay
    from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook as _MB

    st_b.fills = []
    st_b.quarantine = []
    st_b.merge_book = _MB()
    if st_b.dedupe is not None:
        st_b.dedupe._seen = set()
    st_b.accounting = _replay([], hedge_setup_id=SETUP, symbol=SYM, data_source="WORKER")
    _apply_raw(engine_b, st_b, _raw("rh-b1", "rh-oid", "rh-link", "Sell", "40"), RE_HEDGE_50)
    _apply_raw(engine_b, st_b, _raw("rh-b2", "rh-oid", "rh-link", "Sell", "60", etime="2"), RE_HEDGE_50)
    engine_b._persist_fills(st_b)
    apply_worker_applied_fill_exchange_lifecycle(
        sess_b, fills=list(st_b.fills), applied_execution_ids=["rh-b1"],
        applied_fill_orders=[("rh-b1", "rh-oid")])
    apply_worker_applied_fill_exchange_lifecycle(
        sess_b, fills=list(st_b.fills), applied_execution_ids=["rh-b2"],
        applied_fill_orders=[("rh-b2", "rh-oid")])
    assert sess_b["hedge_lifecycle_p1hfg"].get("rehedge_state") != "REHEDGE_FILLED"
    _order_ws_filled(sess_b, cum="100")
    out_late = apply_worker_applied_fill_exchange_lifecycle(
        sess_b, fills=list(st_b.fills), applied_execution_ids=[], applied_fill_orders=[])
    assert out_late and out_late[0].get("order_status") == "Filled"
    assert sess_b["hedge_lifecycle_p1hfg"].get("rehedge_state") == "REHEDGE_FILLED"


def test_r2_filled_with_open_deficit_does_not_complete_rehedge(ph2_env):
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
        apply_worker_applied_fill_exchange_lifecycle,
    )
    from research_charts.hlm_setup_actions_v1 import RE_HEDGE_50

    iso = ph2_env["iso"]
    sess = _rh_session()
    _save(sess, iso)
    engine, st = _engine(ph2_env)

    _order_ws_filled(sess, cum="100")
    _apply_raw(engine, st, _raw("rh-exec-1", "rh-oid", "rh-link", "Sell", "40"), RE_HEDGE_50)
    engine._persist_fills(st)
    assert _ledger_cum(st, "rh-oid") == Decimal("40")

    out = apply_worker_applied_fill_exchange_lifecycle(
        sess, fills=list(st.fills), applied_execution_ids=["rh-exec-1"],
        applied_fill_orders=[("rh-exec-1", "rh-oid")])
    assert out and out[0].get("order_status") == "PartiallyFilled"
    assert sess["hedge_lifecycle_p1hfg"].get("rehedge_state") != "REHEDGE_FILLED"
    assert (sess["order_map"]["rh1"]).get("is_filled") is not True
    # Authoritative Filled evidence must not be degraded by the partial booking,
    # and completion/pending must not be cleared while 60 remain unbooked.
    elc_def = sess["exchange_lifecycle_confirmations"]["re_hedge_50"]
    assert elc_def.get("order_status") == "Filled"
    assert str(elc_def.get("cum_exec_qty")) == "100"
    assert elc_def.get("accounting_complete") is False
    assert (sess.get("execution_accounting_pending") or {}).get("re_hedge_50") is True


def test_r2_new_order_does_not_inherit_prior_accounting_completion(ph2_env):
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
        mark_re_hedge_50_execution_accounting_complete,
        record_execution_ws_fill_exchange_confirmation,
    )
    from research_charts.hlm_setup_actions_v1 import RE_HEDGE_50

    sess = _rh_session()
    record_execution_ws_fill_exchange_confirmation(
        sess, action=RE_HEDGE_50, order_id="rh-oid", order_link_id="rh-link", cum_exec_qty="100")
    mark_re_hedge_50_execution_accounting_complete(sess)
    assert sess["exchange_lifecycle_confirmations"]["re_hedge_50"]["accounting_complete"] is True

    # Replacement order: prior completion must not carry over.
    sess["hedge_lifecycle_p1hfg"]["rehedge_order_id"] = "rh-oid-2"
    sess["order_map"]["rh2"] = {"order_id": "rh-oid-2", "order_link_id": "rh-link-2",
                                "hedge_action": "re_hedge_50", "generation": TG}
    record_execution_ws_fill_exchange_confirmation(
        sess, action=RE_HEDGE_50, order_id="rh-oid-2", order_link_id="rh-link-2", cum_exec_qty="10",
        order_status="PartiallyFilled")
    elc = sess["exchange_lifecycle_confirmations"]["re_hedge_50"]
    assert elc.get("order_id") == "rh-oid-2"
    assert elc.get("accounting_complete") is False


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
                                         "hedge_action": "hedge_close_25", "partial_tp_qty": "100"},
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
    rec = _recover(engine, st, sess, obs, [row])
    assert rec.get("recovered") is True, rec
    assert rec["applied"] and rec["applied"][0].get("order_id") == "oid-x"
    assert _ledger_cum(st, "oid-x") == Decimal("100")

    # Same row shape but without any session binding for the link: the
    # observation link alone must not prove the order identity.
    unbound = dict(sess)
    unbound["order_map"] = {"ll-h": sess["order_map"]["ll-h"]}
    from research_charts.hlm_setup_ledger_v1 import replay_ledger as _replay2

    st.fills = [f for f in st.fills if f.order_id != "oid-x"]
    st.accounting = _replay2(list(st.fills), hedge_setup_id=SETUP, symbol=SYM, data_source="WORKER")
    row2 = _raw("rec-e2", "oid-x", "ll-tp", "Buy", "100", idx=2, etime="2")
    del row2["orderId"]
    rec_unbound = _recover(engine, st, unbound, obs, [row2])
    assert rec_unbound.get("recovered") is not True
    assert _ledger_cum(st, "oid-x") == Decimal("0")


def test_r3_rest_conflicting_id_is_not_booked_or_relabelled(ph2_env):
    sess, engine, st, obs = _r3_setup(ph2_env)
    conflicting = _raw("rec-e1", "oid-y", "ll-tp", "Buy", "100", idx=2)  # same session/link, foreign order
    no_link = _raw("rec-e2", "oid-x", "ll-tp", "Buy", "100", idx=2, etime="2")
    del no_link["orderId"], no_link["orderLinkId"]  # side/idx alone prove nothing
    rec = _recover(engine, st, sess, obs, [conflicting, no_link])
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
    from research_charts.hlm_setup_ledger_v1 import replay_ledger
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
                                          "hedge_action": "hedge_close_25", "generation": 8}
    save_real_session(session, root=ph2_env["iso"]["real_exec"])
    engine = get_engine(symbol=SYM, setup_id=R5_LIVE)
    st = engine.ensure_setup(SYM, R5_SETUP)
    st.fills = []
    st.quarantine = []
    from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook

    st.merge_book = ExecutionMergeBook()
    if st.dedupe is not None:
        st.dedupe._seen = set()
    st.accounting = replay_ledger([], hedge_setup_id=R5_SETUP, symbol=SYM, data_source="WORKER")
    st.recorded_trade_generation = 8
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
    tp_only = [f for f in st.fills if f.order_id == R5_BOUND_OID]
    assert tp_only
    out, om = _r5_closure(session, st, [("e-tp", R5_BOUND_OID)], ledger_fills=tp_only)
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

    _e2, st2, s2 = _r5_setup(ph2_env, monkeypatch, book_tp_qty=250, reduction_qty=250,
                             reduction_oid="foreign-reduction-order", reduction_bound=False)
    out2, om2 = _r5_closure(s2, st2, [("e-tp", R5_BOUND_OID)])
    assert out2.get("primary_tp_evidence") == "partial_leg_fill", out2
    _assert_no_dl007(out2, om2)

    # Generation-foreign archived binding must not count toward the required quantity.
    s2["order_map"]["stale"] = {"order_id": "foreign-reduction-order", "generation": 7,
                                "status": "archived", "hedge_action": "hedge_close_25"}
    out3, om3 = _r5_closure(s2, st2, [("e-tp", R5_BOUND_OID)])
    assert out3.get("primary_tp_evidence") == "partial_leg_fill", out3
    _assert_no_dl007(out3, om3)


def test_r5_partial_exit_does_not_dispatch_dl007(ph2_env, monkeypatch):
    _engine_r5, st, session = _r5_setup(ph2_env, monkeypatch, book_tp_qty=250)
    out, om = _r5_closure(session, st, [("e-tp", R5_BOUND_OID)])
    assert out.get("primary_tp_evidence") == "partial_leg_fill"
    _assert_no_dl007(out, om)


def test_r5_authoritative_full_exit_dispatches_only_hedge_remainder(ph2_env, monkeypatch):
    from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
        clear_recovery_cooldown_for_tests,
        recover_owned_order_executions,
    )
    from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
        apply_worker_applied_fill_exchange_lifecycle,
    )

    engine, st, session = _r5_setup(ph2_env, monkeypatch, book_tp_qty=None)
    # 1) Authoritative order observation through the productive WS order ingest.
    order_msg = {
        "topic": "order.linear",
        "data": [{"symbol": SYM, "orderId": R5_BOUND_OID, "orderLinkId": "ll-tp",
                  "orderStatus": "Filled", "cumExecQty": "500",
                  "updatedTime": "1700000001000", "positionIdx": 2, "side": "Buy"}],
    }
    ingest_results = engine.ingest_ws_message(order_msg)
    owned_rows = [r for r in ingest_results if r.get("observation")]
    assert owned_rows, ingest_results
    observation = owned_rows[0]["observation"]
    # 2) Actual REST recovery (transport list only) books the exit fill.
    clear_recovery_cooldown_for_tests()
    rec = recover_owned_order_executions(
        engine, st, symbol=SYM, session_doc=session, observation=observation,
        executor=_Ex(_FakeOM([_raw("e-tp", R5_BOUND_OID, "ll-tp", "Buy", "500", idx=2, etime="3")])),
        ownership={"ownership": "owned", "action": "MAIN_SHORT_CLOSE"})
    assert rec.get("recovered") is True, rec
    pairs = [(a["exec_id"], a["order_id"]) for a in rec["applied"] if a.get("apply_status") == "applied"]
    assert ("e-tp", R5_BOUND_OID) in pairs
    engine._persist_fills(st)
    # 3) Worker lifecycle stage for the recovered fills.
    apply_worker_applied_fill_exchange_lifecycle(
        session, fills=list(st.fills), applied_execution_ids=[e for e, _ in pairs],
        applied_fill_orders=pairs)
    # 4) Closure + active coordinator with the recovered pair handoff.
    out, om = _r5_closure(session, st, pairs)
    assert out.get("primary_tp_evidence") == "booked_leg_fill", out
    assert ((out.get("dl007_plan") or {}).get("status")) == "ARMED"
    assert len(om.market_closes) == 1
    close = om.market_closes[0]
    assert Decimal(str(close["qty"])) == Decimal("250")
    assert int(close["positionIdx"]) == 1
    # Follow tick without new applies must not dispatch a duplicate.
    out2, om2 = _r5_closure(session, st, [])
    _assert_no_dl007(out2, om2)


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


def _tick_ws_ingest_only():
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick

    return process_real_worker_tick(symbol=SYM, live_setup_id=LIVE, setup_id=LIVE,
                                    executor=type("E", (), {})(), observe_only=False,
                                    ws_ingest_only=True)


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

    orig = _lifomod.apply_worker_applied_fill_exchange_lifecycle

    def _spy(sess_doc, *, fills, applied_execution_ids, applied_fill_orders=None):
        out = orig(sess_doc, fills=fills, applied_execution_ids=applied_execution_ids,
                   applied_fill_orders=applied_fill_orders)
        disk = _load(iso)
        pend = dict(disk.get("execution_accounting_pending") or {})
        pend["re_hedge_50"] = True  # concurrent foreign pending write after tick load
        disk["execution_accounting_pending"] = pend
        _save(disk, iso)
        return out

    monkeypatch.setattr(_lifomod, "apply_worker_applied_fill_exchange_lifecycle", _spy)
    _tick_ws_ingest_only()

    reloaded = _load(iso)
    assert reloaded.get("execution_accounting_pending") == {"re_hedge_50": True}


def test_r1_pending_persist_cannot_clear_replacement_generation(ph2_env, monkeypatch):
    _r1_setup(ph2_env, monkeypatch)
    iso = ph2_env["iso"]
    import research_charts.hlm_order_exchange_lifecycle_integration_v1 as _lifomod

    orig = _lifomod.apply_worker_applied_fill_exchange_lifecycle

    def _spy(sess_doc, *, fills, applied_execution_ids, applied_fill_orders=None):
        out = orig(sess_doc, fills=fills, applied_execution_ids=applied_execution_ids,
                   applied_fill_orders=applied_fill_orders)
        disk = _load(iso)
        disk["trade_generation"] = TG + 1  # replacement generation between snapshot and persist
        disk["execution_accounting_pending"] = {"hedge_close_25": True}
        elc = dict(disk.get("exchange_lifecycle_confirmations") or {})
        row = dict(elc.get("hedge_close_25") or {})
        row["trade_generation"] = TG + 1
        elc["hedge_close_25"] = row
        disk["exchange_lifecycle_confirmations"] = elc
        _save(disk, iso)
        return out

    monkeypatch.setattr(_lifomod, "apply_worker_applied_fill_exchange_lifecycle", _spy)
    _tick_ws_ingest_only()

    reloaded = _load(iso)
    assert reloaded.get("trade_generation") == TG + 1
    assert (reloaded.get("execution_accounting_pending") or {}).get("hedge_close_25") is True

    # Same-generation replacement binding between snapshot and persist must survive.
    _r1_setup(ph2_env, monkeypatch)

    def _spy_same_gen(sess_doc, *, fills, applied_execution_ids, applied_fill_orders=None):
        out = orig(sess_doc, fills=fills, applied_execution_ids=applied_execution_ids,
                   applied_fill_orders=applied_fill_orders)
        disk = _load(iso)

        def _replace(current):
            current["hedge_lifecycle_p1hfg"]["tp_order_id"] = "replacement-same-generation"
            current["execution_accounting_pending"] = {"hedge_close_25": True}

        from research_charts.hlm_live_real_store_v1 import mutate_real_session as _mut

        _mut(SYM, LIVE, _replace)
        return out

    monkeypatch.setattr(_lifomod, "apply_worker_applied_fill_exchange_lifecycle", _spy_same_gen)
    _tick_ws_ingest_only()

    reloaded2 = _load(iso)
    assert reloaded2["hedge_lifecycle_p1hfg"].get("tp_order_id") == "replacement-same-generation"
    assert (reloaded2.get("execution_accounting_pending") or {}).get("hedge_close_25") is True
