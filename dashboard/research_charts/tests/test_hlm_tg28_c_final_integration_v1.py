"""TG28-C final integration — ordering, full lifecycle, foreign TP, historical recovery (isolated)."""

from __future__ import annotations

import hashlib
import json
import shutil
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED, reconcile_after_worker_fills
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_real_exit_leg_v1 import build_exit_leg_record, leg_is_exchange_confirmed, merge_exit_leg_into_store
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_native_exit_order_binding_v1 import (
    bind_native_exit_rest_after_trading_stop,
    maybe_bind_native_exit_order_observation,
)
from research_charts.hlm_order_authority_integration_v1 import ingest_ws_order_message_for_sessions
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, apply_fill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trading_box_v2_authority_v1 import build_trading_box_v2_authoritative
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine, retire_worker_trade_for_completed_session
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership
from research_charts.hlm_live_preview_strategy_editable_v1 import partial_tp_preview_strategy_editable

_FIX = Path(__file__).resolve().parent / "fixtures" / "hlm_tg28_c_native_exit_ws_v1.json"
_WS = json.loads(_FIX.read_text(encoding="utf-8"))
_SYM = "DOGEUSDT"
_SETUP = "hlm-dogeusdt-baee881d"
_LIVE = f"{_SETUP}-live"
_TG = 28
_LONG_OID = "911a7ae5-1516-42ab-9cb5-68cca57f9207"
_SHORT_OID = "0818a429-2c73-4a36-a1ce-a66d208fb7b9"
_PROD_SESSION = Path(__file__).resolve().parents[1] / "user_data" / "hlm_live_real_exec_v1" / f"{_SYM}_{_LIVE}_real_exec.json"
_PROD_LEDGER = Path(__file__).resolve().parents[1] / "user_data" / "hlm_worker" / f"ledger_{_SETUP}.json"


def _prod_file_hashes() -> dict[str, str]:
    out: dict[str, str] = {}
    for path in (_PROD_SESSION, _PROD_LEDGER):
        if path.is_file():
            out[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def _flat_snap(**kw):
    base = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    base.update(kw)
    return base


def _order_message(row: dict) -> dict:
    return {"topic": "order.linear", "data": [row]}


def _execution_message(row: dict) -> dict:
    return {"topic": "execution.linear", "data": [row]}


def _obs_from_row(row: dict) -> dict:
    ing = ingest_ws_order_row(row)
    assert ing.get("ok"), ing
    return dict(ing["observation"])


def _rest_bind_leg(sess: dict, leg: str, row: dict, *, before: list[dict] | None = None) -> dict:
    before_list = list(before or [])
    return bind_native_exit_rest_after_trading_stop(
        sess,
        leg=leg,
        symbol=_SYM,
        executor=None,
        open_orders_before=before_list,
        open_orders_after=before_list + [row],
    )


def _rest_bind_tg28_both(sess: dict) -> None:
    assert _rest_bind_leg(sess, "long_tp", _WS["long_tp_order_row"]).get("bound")
    assert _rest_bind_leg(sess, "short_sl", _WS["short_sl_order_row"], before=[_WS["long_tp_order_row"]]).get("bound")


def _tg28_session_base() -> dict:
    snap = {
        "status": STATUS_CONFIRMED,
        "schema": "hlm_confirmed_position_snapshot_v1",
        "trade_generation": _TG,
        "ledger_revision": "tg28-integration",
        "long_qty": "500",
        "short_qty": "250",
        "long_avg": "0.05031",
        "short_avg": "0.05029",
        "fill_count": 5,
    }
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "hlm_session_owned": True,
        "dynamic_exits_armed": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": 14,
        "accounting": {"long_qty": "500", "short_qty": "250"},
        "order_map": {
            "live-entry": {"order_id": "02fb4c5f-0950-495b-9ff4-18b2e51405da", "order_link_id": "h:bb600d70:aaf5b3d5:g14"},
            "ll-partial": {"order_id": "c2a3e8cf-partial", "hedge_action": "hedge_close_25"},
        },
        "exit_legs": {
            "long_tp": {
                "leg": "long_tp",
                "symbol": _SYM,
                "position_idx": 1,
                "trade_generation": _TG,
                "live_setup_id": _LIVE,
                "exchange_confirmed_price": "0.05024",
                "confirmation_status": "exchange_confirmed",
                "exit_phase_owner": "dynamic",
                "native_exit_bind_pending": True,
            },
            "short_sl": {
                "leg": "short_sl",
                "symbol": _SYM,
                "position_idx": 2,
                "trade_generation": _TG,
                "live_setup_id": _LIVE,
                "exchange_confirmed_price": "0.05023",
                "confirmation_status": "exchange_confirmed",
                "exit_phase_owner": "dynamic",
                "native_exit_bind_pending": True,
            },
        },
        "confirmed_position_snapshot": snap,
    }


def _preview_with_execution_lines() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 3,
        "real_session_active": True,
        "strategy": {"planned_long_qty": "500"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "ll-hedge",
                "exchange_order_id": "5c86d8eb-fb4f-4ffd-9ec1-afb2f672f863",
                "exchange_status": "ACTIVE",
            },
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "ll-partial",
                "exchange_order_id": "c2a3e8cf-partial",
                "exchange_status": "ACTIVE",
            },
        ],
        "archived_action_lines": [],
    }


def _mock_reconcile_executor(long_tp: str = "0.05024", short_sl: str = "0.05023"):
    class _Ex:
        def reconcile_positions(self, symbol: str) -> dict:
            return {
                "ok": True,
                "positions": {
                    "symbol": _SYM,
                    "long": [{"size": "500", "avgPrice": "0.05001", "positionIdx": 1, "takeProfit": long_tp}],
                    "short": [{"size": "250", "avgPrice": "0.05029", "positionIdx": 2, "stopLoss": short_sl}],
                },
            }

    return _Ex()


def _seed_worker_pre_close(engine: HlmWorkerEngine, st) -> None:
    st.accounting = HlmAccountingState(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.05001"),
        short_qty=Decimal("250"),
        short_avg=Decimal("0.05029"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.1"),
        funding_net=Decimal("0"),
        fill_count=5,
        ledger_revision="tg28-int",
        data_source="TEST",
        accounting_status="ok",
    )
    st.mark_startup_authority_established(_TG)


def _ingest_execs(engine: HlmWorkerEngine, rows: list[dict]) -> list[str]:
    applied: list[str] = []
    for row in rows:
        batch = engine.ingest_ws_message(_execution_message(row))
        for r in batch:
            if r.get("applied") == "applied":
                applied.append(str(r.get("exec_id")))
        batch2 = engine.ingest_ws_message(_execution_message(row))
        for r in batch2:
            if r.get("applied") == "applied":
                applied.append(str(r.get("exec_id")))
    return applied


@pytest.fixture()
def tg28_int_env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _SETUP}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    clear_order_authority_store()
    yield iso


def test_ws_order_before_rest_confirmation_then_no_lost_executions(tg28_int_env, monkeypatch):
    """WS arrives before REST-confirmed leg; bind after REST; early exec recovered via re-ingest."""
    sess = _tg28_session_base()
    legs = dict(sess["exit_legs"])
    legs["long_tp"] = {
        "leg": "long_tp",
        "symbol": _SYM,
        "position_idx": 1,
        "trade_generation": _TG,
        "live_setup_id": _LIVE,
        "requested_normalized_price": "0.05024",
        "confirmation_status": "api_ack_pending_rest",
    }
    sess["exit_legs"] = legs
    save_real_session(sess)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda: [(_SYM, _LIVE, sess)],
    )
    obs = _obs_from_row(_WS["long_tp_order_row"])
    pre = maybe_bind_native_exit_order_observation(sess, obs, raw_row=_WS["long_tp_order_row"])
    assert pre.get("reason") == "exit_leg_not_exchange_confirmed"

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_worker_pre_close(engine, st)
    early = engine.ingest_ws_message(_execution_message(_WS["long_close_execution"]))
    assert any(r.get("ownership", {}).get("reason") == "unknown_order_id" for r in early if r.get("ownership"))

    row = build_exit_leg_record(
        leg="long_tp",
        symbol=_SYM,
        session_doc=sess,
        prep={"body": {"takeProfit": "0.05024"}},
        submit={"ok": True, "exchange_success": True},
        existing=legs["long_tp"],
        want_price="0.05024",
        executor=_mock_reconcile_executor(),
    )
    merge_exit_leg_into_store(legs, "long_tp", row)
    sess["exit_legs"] = legs
    assert leg_is_exchange_confirmed(sess["exit_legs"]["long_tp"])
    assert sess["exit_legs"]["long_tp"].get("native_exit_bind_pending")
    save_real_session(sess)

    _rest_bind_leg(sess, "long_tp", _WS["long_tp_order_row"])
    assert sess["exit_legs"]["long_tp"].get("order_id") == _LONG_OID
    save_real_session(sess)
    applied = _ingest_execs(engine, [_WS["long_close_execution"]])
    assert applied == ["d96ae513-916c-5e04-9915-bff4a2845c1e"]
    assert st.accounting.long_qty == Decimal("0")


def test_rest_confirmation_before_ws_order_observation(tg28_int_env, monkeypatch):
    """REST-confirmed leg + pending bind, then WS order, then executions once."""
    sess = _tg28_session_base()
    save_real_session(sess)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda: [(_SYM, _LIVE, sess)],
    )
    _rest_bind_tg28_both(sess)
    assert sess["exit_legs"]["long_tp"]["order_id"] == _LONG_OID
    assert sess["exit_legs"]["short_sl"]["order_id"] == _SHORT_OID
    save_real_session(sess)

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_worker_pre_close(engine, st)
    applied = _ingest_execs(engine, [_WS["long_close_execution"], _WS["short_close_execution"]])
    assert len(applied) == 2
    assert st.accounting.long_qty == Decimal("0")
    assert st.accounting.short_qty == Decimal("0")


def test_flat_release_invokes_cancel_port_when_linked_open_orders_remain(tg28_int_env, monkeypatch):
    """Flat reconcile calls cancel_all_setup_orders_real when REST shows open linked orders (no status preset)."""
    iso = tg28_int_env
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    from hlm.reconciliation.reconciliation_runtime_ports import install_reconciliation_runtime_ports

    cancel_calls: list[dict] = []

    def _fake_cancel(executor, *, symbol, setup_id, live_setup_id):
        cancel_calls.append({"symbol": symbol, "setup_id": setup_id, "live_setup_id": live_setup_id})
        return {"ok": True, "actual_exchange_writes": 0}

    install_reconciliation_runtime_ports(cancel_all_setup_orders_real=_fake_cancel)
    prefetch_calls = {"n": 0}

    def _prefetch_after_cancel(*_a, **_k):
        prefetch_calls["n"] += 1
        return _flat_snap(open_orders_total=0 if prefetch_calls["n"] >= 1 else 2)

    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.prefetch_exchange_snapshot",
        _prefetch_after_cancel,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._authoritative_exchange_flat_evidence",
        lambda *a, **k: True,
    )
    sess = _tg28_session_base()
    sess["confirmed_position_snapshot"] = {
        **(sess.get("confirmed_position_snapshot") or {}),
        "long_qty": "0",
        "short_qty": "0",
    }
    save_real_session(sess, root=iso["real_exec"])
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        executor=MagicMock(),
        exec_root=iso["real_exec"],
        exchange_snapshot=_flat_snap(open_orders_total=2),
        operator="tg28_c_cancel_gate",
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert cancel_calls, out
    assert out.get("released"), out


def test_early_close_exec_rest_recovery_after_native_bind(tg28_int_env, monkeypatch):
    """Production path: quarantined WS exec → bind → Filled order observation → recover_owned (REST list)."""
    from research_charts.hlm_worker_execution_accounting_recovery_v1 import (
        clear_recovery_cooldown_for_tests,
        ledger_exec_qty_for_order,
        recover_owned_order_executions,
    )
    from research_charts.scripts.hlm_p5_fake_exchange_v1 import P5IncidentFakeOM

    clear_recovery_cooldown_for_tests()
    sess = _tg28_session_base()
    save_real_session(sess)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda: [(_SYM, _LIVE, sess)],
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_worker_pre_close(engine, st)
    early = engine.ingest_ws_message(_execution_message(_WS["long_close_execution"]))
    assert any(r.get("ownership", {}).get("reason") == "unknown_order_id" for r in early)

    _rest_bind_leg(sess, "long_tp", _WS["long_tp_order_row"])
    save_real_session(sess)

    om = P5IncidentFakeOM()
    om.add_simulated_execution(_WS["long_close_execution"])

    class _Exec:
        def _om_or_load(self):
            return om

    filled_row = {
        **_WS["long_tp_order_row"],
        "orderStatus": "Filled",
        "cumExecQty": "500",
        "updatedTime": "1797772161588",
    }
    obs = _obs_from_row(filled_row)
    from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership

    own = resolve_order_ownership(obs, session_doc=sess)
    rec = recover_owned_order_executions(
        engine,
        st,
        symbol=_SYM,
        session_doc=sess,
        observation=obs,
        executor=_Exec(),
        ownership=own,
    )
    assert rec.get("recovered"), rec
    assert ledger_exec_qty_for_order(st, _LONG_OID) == Decimal("500")
    assert st.accounting.long_qty == Decimal("0")


def test_identical_price_foreign_without_hlm_pending_not_adopted(tg28_int_env):
    sess = _tg28_session_base()
    legs = dict(sess["exit_legs"])
    legs["long_tp"]["native_exit_bind_pending"] = False
    legs["long_tp"]["order_id"] = None
    sess["exit_legs"] = legs
    foreign = dict(_WS["long_tp_order_row"])
    foreign["orderId"] = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    obs = _obs_from_row(foreign)
    bind = maybe_bind_native_exit_order_observation(sess, obs, raw_row=foreign)
    assert bind.get("reason") in ("native_exit_bind_not_pending", "rest_authoritative_bind_required")
    owner = classify_event_ownership(
        order_link_id="",
        order_id=foreign["orderId"],
        symbol=_SYM,
        active_setups={_SYM: _SETUP},
        session_doc=sess,
        position_idx=1,
        side="Sell",
    )
    assert owner["ownership"] == "quarantine"


def test_identical_price_foreign_with_pending_not_adopted_without_new_rest_diff(tg28_int_env):
    """Foreign manual TP at same trigger is not bound without a new open-order diff row."""
    sess = _tg28_session_base()
    foreign = dict(_WS["long_tp_order_row"])
    foreign["orderId"] = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    bind = bind_native_exit_rest_after_trading_stop(
        sess,
        leg="long_tp",
        symbol=_SYM,
        executor=None,
        open_orders_before=[foreign],
        open_orders_after=[foreign],
    )
    assert bind.get("reason") == "native_exit_order_not_found"
    obs = _obs_from_row(foreign)
    bind_ws = maybe_bind_native_exit_order_observation(sess, obs, raw_row=foreign)
    assert bind_ws.get("reason") == "rest_authoritative_bind_required"


def test_full_tg28_closure_worker_lifecycle(tg28_int_env, monkeypatch):
    iso = tg28_int_env
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    from hlm.reconciliation.reconciliation_runtime_ports import install_reconciliation_runtime_ports

    cancel_calls: list[dict] = []

    def _fake_cancel(executor, *, symbol, setup_id, live_setup_id):
        cancel_calls.append({"symbol": symbol, "setup_id": setup_id, "live_setup_id": live_setup_id})
        return {"ok": True, "actual_exchange_writes": 0}

    install_reconciliation_runtime_ports(cancel_all_setup_orders_real=_fake_cancel)
    prefetch_calls = {"n": 0}

    def _prefetch_after_cancel(*_a, **_k):
        prefetch_calls["n"] += 1
        return _flat_snap(open_orders_total=0 if prefetch_calls["n"] >= 1 else 2)

    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.prefetch_exchange_snapshot",
        _prefetch_after_cancel,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._authoritative_exchange_flat_evidence",
        lambda *a, **k: True,
    )

    sess = _tg28_session_base()
    preview = _preview_with_execution_lines()
    save_real_session(sess, root=iso["real_exec"])
    from research_charts.hlm_live_store_v1 import save_preview

    save_preview(preview, root=iso["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda: [(_SYM, _LIVE, sess)],
    )
    _rest_bind_tg28_both(sess)
    save_real_session(sess, root=iso["real_exec"])

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_worker_pre_close(engine, st)
    applied = _ingest_execs(engine, [_WS["long_close_execution"], _WS["short_close_execution"]])
    assert set(applied) == {
        "d96ae513-916c-5e04-9915-bff4a2845c1e",
        "6a05047a-1b08-5a02-87ea-444961495d8a",
    }
    assert st.accounting.long_qty == Decimal("0") and st.accounting.short_qty == Decimal("0")

    sess["accounting"] = st.accounting.to_dict()
    sess["confirmed_position_snapshot"] = {
        "status": STATUS_CONFIRMED,
        "trade_generation": _TG,
        "long_qty": "0",
        "short_qty": "0",
        "fill_count": st.accounting.fill_count,
        "ledger_revision": st.accounting.ledger_revision,
    }

    class _FlatExec:
        def reconcile_positions(self, symbol: str) -> dict:
            return {"ok": True, "positions": {"symbol": _SYM, "long": [], "short": []}}

    assert reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=sess,
        ledger=st.accounting,
        applied_execution_ids=list(set(applied)),
        executor=_FlatExec(),
    ).get("ok")

    sess["post_fill_rest_ledger_mismatch"] = None
    save_real_session(sess, root=iso["real_exec"])

    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        executor=MagicMock(),
        preview=preview,
        preview_root=iso["preview"],
        persist_preview=True,
        exec_root=iso["real_exec"],
        exchange_snapshot=_flat_snap(open_orders_total=0),
        operator="tg28_c_integration",
        worker_state=st,
        worker_accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert out.get("released"), {k: out.get(k) for k in ("released", "blocked", "reason", "atomic_revalidation")}
    after = load_real_session(_SYM, _LIVE, root=iso["real_exec"])
    assert after.get("real_session_active") is False
    assert after.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert "exit_legs" not in after
    assert (after.get("terminal_exit_leg_records") or [])[-1].get("exit_legs")

    retire = retire_worker_trade_for_completed_session(after, reason="flat_position_reconcile", executor=_FlatExec())
    assert retire and retire.get("ok")

    for line in preview.get("action_lines") or []:
        assert "exchange_order_id" not in line or not line.get("exchange_order_id")
    assert partial_tp_preview_strategy_editable(after)
    box = build_trading_box_v2_authoritative(preview, session_doc=after)
    assert box.get("phase") == "flat_retired"


def test_historical_tg28_recovery_isolated_copy(tg28_int_env, monkeypatch):
    if not _PROD_SESSION.is_file():
        pytest.skip("production session snapshot not present on host")
    prod_before = _prod_file_hashes()
    iso = tg28_int_env
    shutil.copy2(_PROD_SESSION, iso["real_exec"] / _PROD_SESSION.name)
    if _PROD_LEDGER.is_file():
        ledger_dst = iso["ud"] / "hlm_worker" / _PROD_LEDGER.name
        ledger_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_PROD_LEDGER, ledger_dst)

    sess = json.loads((iso["real_exec"] / _PROD_SESSION.name).read_text(encoding="utf-8"))
    assert int(sess.get("trade_generation") or 0) == _TG
    legs = dict(sess.get("exit_legs") or {})
    legs["long_tp"] = {
        **(legs.get("long_tp") or {}),
        "order_id": _LONG_OID,
        "native_order_bound": True,
        "native_exit_bind_pending": False,
        "exchange_confirmed_price": "0.05016",
        "confirmation_status": "exchange_confirmed",
        "trade_generation": _TG,
        "position_idx": 1,
        "live_setup_id": _LIVE,
    }
    legs["short_sl"] = {
        **(legs.get("short_sl") or {}),
        "order_id": _SHORT_OID,
        "native_order_bound": True,
        "native_exit_bind_pending": False,
        "exchange_confirmed_price": "0.05023",
        "confirmation_status": "exchange_confirmed",
        "trade_generation": _TG,
        "position_idx": 2,
        "live_setup_id": _LIVE,
    }
    sess["exit_legs"] = legs
    sess["real_session_active"] = True
    sess["hlm_session_owned"] = True
    save_real_session(sess, root=iso["real_exec"])

    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda: [(_SYM, _LIVE, sess)],
    )
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    if _PROD_LEDGER.is_file():
        raw = json.loads(ledger_dst.read_text(encoding="utf-8"))
        fills = raw.get("fills") or []
        st.accounting = replay_ledger([], hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")
        seen: set[str] = set()
        for fr in fills:
            apply_fill(
                st.accounting,
                HlmSetupFill(
                    hedge_setup_id=_SETUP,
                    symbol=_SYM,
                    execution_id=str(fr["execution_id"]),
                    order_id=str(fr.get("order_id") or ""),
                    order_link_id=fr.get("order_link_id"),
                    timestamp=str(fr.get("timestamp") or "0"),
                    side=str(fr["side"]),
                    position_idx=int(fr.get("positionIdx") or fr.get("position_idx") or 1),
                    action=str(fr["action"]),
                    qty=Decimal(str(fr["qty"])),
                    fill_price=Decimal(str(fr["fill_price"])),
                    fee=Decimal(str(fr.get("fee") or "0")),
                    fee_currency=str(fr.get("fee_currency") or "USDT"),
                    data_source="TEST",
                ),
                seen=seen,
            )
        st.mark_startup_authority_established(_TG)
    else:
        _seed_worker_pre_close(engine, st)

    applied = _ingest_execs(engine, [_WS["long_close_execution"], _WS["short_close_execution"]])
    assert len(applied) == 2
    assert st.accounting.long_qty == Decimal("0") and st.accounting.short_qty == Decimal("0")

    from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership

    for leg_key, oid in (("long_tp_order_row", _LONG_OID), ("short_sl_order_row", _SHORT_OID)):
        row = {**_WS[leg_key], "orderId": oid, "orderStatus": "Filled"}
        own = resolve_order_ownership(_obs_from_row(row), session_doc=sess)
        assert own.get("ownership") == "owned", own
    assert _prod_file_hashes() == prod_before, "production session/ledger files must be unchanged"


if __name__ == "__main__":
    pytest.main([__file__, "-q"])