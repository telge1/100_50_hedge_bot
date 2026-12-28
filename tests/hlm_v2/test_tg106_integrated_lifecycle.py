"""Integrated DEV reproduction: tg25 stale ledger, clean START, entry/hedge/partial-TP (both directions)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

import pytest

from research_charts.hlm_central_state_snapshot_v1 import S4_HEDGE_PENDING, S5_HEDGE_CONFIRMED, derive_hlm_main_state
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_clean_start_v1 import prepare_automatic_clean_start_for_real_trade
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_central_post_fill_reconcile_v1 import (
    STATUS_CONFIRMED,
    accounting_for_order_functions,
    reconcile_after_worker_fills,
)
from hlm.reconciliation.post_fill_reconcile import dependent_position_writes_blocked
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_setup_actions_v1 import MAIN_LONG_OPEN, MAIN_SHORT_OPEN
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.tests.test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1 import (
    _HEDGE_REF,
    _SHORT_QTY,
    _Tg14OM,
    _ingest,
    _preview,
)

_SYM = "DOGEUSDT"
_PRIMARY_QTY = "500"
_HEDGE_QTY = "250"
_ENTRY_FILL = "0.04786"
_HEDGE_FILL = "0.04791"
_ENTRY_LINK_GEN = 60


@dataclass(frozen=True)
class _DirectionCase:
    label: str
    base: str
    primary_open_action: str
    entry_side: str
    entry_idx: int
    hedge_side: str
    hedge_idx: int
    primary_side: str
    state_before_hedge_fill: str
    stale_fill_side: str
    stale_fill_idx: int


_DIRECTIONS = (
    _DirectionCase(
        label="long_primary",
        base="hlm-tg25-int-long",
        primary_open_action=MAIN_LONG_OPEN,
        entry_side="Buy",
        entry_idx=1,
        hedge_side="Sell",
        hedge_idx=2,
        primary_side="long",
        state_before_hedge_fill=S4_HEDGE_PENDING,
        stale_fill_side="Buy",
        stale_fill_idx=1,
    ),
    _DirectionCase(
        label="short_primary",
        base="hlm-tg25-int-short",
        primary_open_action=MAIN_SHORT_OPEN,
        entry_side="Sell",
        entry_idx=2,
        hedge_side="Buy",
        hedge_idx=1,
        primary_side="short",
        state_before_hedge_fill=S4_HEDGE_PENDING,
        stale_fill_side="Sell",
        stale_fill_idx=2,
    ),
)


@pytest.fixture(autouse=True)
def _tg25_module_isolation():
    from hlm.positions.confirmed_runtime import clear_position_authority_store
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports

    clear_position_authority_store()
    _wire_persistence_runtime_ports()
    yield
    clear_position_authority_store()


@pytest.fixture(params=_DIRECTIONS, ids=[d.label for d in _DIRECTIONS])
def tg25_integrated_env(tmp_path, monkeypatch, request):
    from hlm.observability import configure_observability, shutdown_observability
    from hlm.positions.confirmed_runtime import clear_position_authority_store
    from research_charts.hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    direction: _DirectionCase = request.param
    log_root = tmp_path / f"tg25-{direction.label}" / "observability_logs"
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(log_root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    configure_observability(force=True)
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / f"tg25-{direction.label}")
    clear_position_authority_store()
    _wire_persistence_runtime_ports()
    _wire_reconciliation_runtime_ports()
    _wire_execution_runtime_ports()
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp

    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5})
    persist_initial_long_tp(hedge_setup_id=direction.base, symbol=_SYM, price=Decimal("0.04810"))
    reg_path = paths["ud"] / "hlm_symbol_setups.json"
    reg_path.write_text(json.dumps({_SYM: direction.base}), encoding="utf-8")

    def _registry_snapshot() -> dict:
        return {"symbol_setups": {_SYM: direction.base}}

    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.registry_snapshot", _registry_snapshot)
    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.registry_snapshot", _registry_snapshot)
    yield paths, worker_dir, direction, log_root


def _preview_for_direction(direction: _DirectionCase, *, trade_generation: int) -> dict:
    preview = _preview(trade_generation=trade_generation)
    sid = f"{direction.base}-live"
    preview["live_setup_id"] = sid
    preview["symbol"] = _SYM
    strat = dict(preview.get("strategy") or {})
    if direction.primary_side == "short":
        # Preparation pipeline reads planned_long_qty even for SHORT_PRIMARY (mirrored dry-run contract).
        strat["planned_long_qty"] = _PRIMARY_QTY
        strat["primary_side"] = "short"
        strat["preparation_mode"] = "full_hedge"
        preview["primary_side"] = "short"
        # Mirrored triggers: protective hedge fires on adverse move up (Last below stop).
        _short_last = "0.04850"
        for line in preview.get("action_lines") or []:
            act = line.get("hedge_action")
            if act == "hedge_open_50":
                line["trigger_direction"] = "up"
                line["trigger_price_exchange"] = "0.04900"
            elif act == "hedge_close_25":
                line["trigger_direction"] = "down"
                line["trigger_price_exchange"] = "0.04820"
            elif act == "re_hedge_50":
                line["trigger_direction"] = "up"
                line["trigger_price_exchange"] = "0.04910"
        preview.setdefault("exchange_snapshot_ref", {})["last_price"] = _short_last
    preview["strategy"] = strat
    return preview


def _confirmed_snapshot(direction: _DirectionCase, *, trade_generation: int) -> dict:
    snap = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "trade_generation": trade_generation,
        "long_qty": "0",
        "short_qty": "0",
    }
    if direction.primary_side == "long":
        snap["long_qty"] = _PRIMARY_QTY
        snap["long_avg"] = _ENTRY_FILL
    else:
        snap["short_qty"] = _PRIMARY_QTY
        snap["short_avg"] = _ENTRY_FILL
    return snap


def _position_authority(direction: _DirectionCase, *, trade_generation: int) -> dict:
    if direction.primary_side == "long":
        return {
            "trade_generation": trade_generation,
            "long_state": "CONFIRMED_ACTIVE",
            "observed_rest_long_qty": _PRIMARY_QTY,
            "freshness": "fresh",
            "data_validity": "valid",
        }
    return {
        "trade_generation": trade_generation,
        "short_state": "CONFIRMED_ACTIVE",
        "observed_rest_short_qty": _PRIMARY_QTY,
        "freshness": "fresh",
        "data_validity": "valid",
    }


def _ingest_execution_linear(
    engine: HlmWorkerEngine,
    exec_id: str,
    *,
    link: str,
    side: str,
    qty: str,
    price: str,
    idx: int,
    order_id: str,
) -> list[str]:
    """Single full WS leg (avoids fast/full duplicate-upgrade edge in isolated tests)."""
    rows = engine.ingest_ws_message(
        {
            "topic": "execution.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "execId": exec_id,
                    "orderId": order_id,
                    "orderLinkId": link,
                    "side": side,
                    "execQty": qty,
                    "execPrice": price,
                    "execType": "Trade",
                    "execTime": "1700000000999",
                    "execFee": "0.01",
                    "feeCurrency": "USDT",
                    "positionIdx": idx,
                }
            ],
        }
    )
    return [str(r.get("applied") or r.get("status")) for r in rows]


def _sync_mock_exchange_from_book(
    om: _Tg14OM,
    book: dict[str, str],
    direction: _DirectionCase,
    *,
    entry_avg: str | None = None,
    hedge_avg: str | None = None,
) -> None:
    om._long = Decimal(book["long_qty"])
    om._short = Decimal(book["short_qty"])
    if direction.primary_side == "long":
        om._long_avg = entry_avg or "0"
        om._short_avg = hedge_avg or "0"
    else:
        om._short_avg = entry_avg or "0"
        om._long_avg = hedge_avg or "0"


def _assert_reconcile_confirmed(recon: dict, *, sess: dict) -> None:
    assert recon.get("ok") is True, recon
    snap = dict(sess.get("confirmed_position_snapshot") or {})
    assert snap.get("status") == STATUS_CONFIRMED, snap
    assert not snap.get("reconciliation_blockers"), snap
    assert not dependent_position_writes_blocked(sess), snap


def _exchange_book(direction: _DirectionCase, *, hedge_filled: bool = False) -> dict[str, str]:
    if direction.primary_side == "long":
        return {
            "long_qty": _PRIMARY_QTY,
            "short_qty": _HEDGE_QTY if hedge_filled else "0",
        }
    return {
        "long_qty": _HEDGE_QTY if hedge_filled else "0",
        "short_qty": _PRIMARY_QTY,
    }


def test_production_tg25_clean_start_entry_hedge_partial_tp_integrated(tg25_integrated_env) -> None:
    paths, worker_dir, direction, _log_root = tg25_integrated_env
    sid = f"{direction.base}-live"
    om = _Tg14OM()

    def _isolated_position_read(*, symbol, category="linear"):
        import time

        raw = om.fetch_positions_direct(symbol)

        assert raw["ok"] is True
        assert isinstance(raw["positions"], list)

        return {
            "ok": True,
            "transport_status": "success",
            "data_validity": "valid",
            "positions": raw["positions"],
            "reason": None,
            "received_timestamp": time.time(),
            "read_contract": "isolated_tg104_position_read",
        }

    om.fetch_positions_read_result = _isolated_position_read
    ex = HlmLiveRealExecutor(order_manager=om)

    worker_dir.joinpath(f"ledger_{direction.base}.json").write_text(
        json.dumps(
            {
                "setup_id": direction.base,
                "symbol": _SYM,
                "trade_generation": 25,
                "fills": [
                    {
                        "execution_id": "exec-hist-25",
                        "order_link_id": f"{direction.base}|live-entry|tg25",
                        "action": direction.primary_open_action,
                        "side": direction.stale_fill_side,
                        "positionIdx": direction.stale_fill_idx,
                        "qty": _PRIMARY_QTY,
                        "fill_price": "0.12",
                        "timestamp": "2026-12-15T15:00:00Z",
                        "data_source": "WORKER",
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    flat = {
        "symbol": _SYM,
        "live_setup_id": sid,
        "trade_generation": 1,
        "entry_order_link_generation": _ENTRY_LINK_GEN,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "real_session_active": False,
        "pending_entry_session_active": False,
        "primary_side": direction.primary_side,
    }
    save_real_session(flat, root=paths["real_exec"])
    preview = _preview_for_direction(direction, trade_generation=1)
    save_preview(preview, root=paths["preview"])

    clean = prepare_automatic_clean_start_for_real_trade(
        flat,
        preview,
        symbol=_SYM,
        live_setup_id=sid,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=om,
    )
    assert clean.get("applied") is True, clean
    from research_charts.hlm_live_real_clean_start_v1 import (
        capture_clean_start_disk_observation_anchor,
        persist_automatic_clean_start_session,
    )
    from research_charts.hlm_worker_engine_v1 import synchronize_worker_trade_generation_for_new_entry

    anchor = capture_clean_start_disk_observation_anchor(
        flat,
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )
    prior = persist_automatic_clean_start_session(
        dict(clean["session"]),
        symbol=_SYM,
        live_setup_id=sid,
        cleared_fields=list(clean.get("cleared_fields") or []),
        root=paths["real_exec"],
        preflight_anchor=anchor,
        worker_sync_pending_commit=True,
    )
    sync = synchronize_worker_trade_generation_for_new_entry(
        prior,
        symbol=_SYM,
        live_setup_id=sid,
        executor=om,
    )
    assert sync.get("ok"), sync
    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or {}
    assert int(sess.get("trade_generation") or 0) == 26

    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, direction.base)
    assert st.recorded_trade_generation == 26
    assert st.accounting.long_qty == Decimal("0")
    assert st.accounting.short_qty == Decimal("0")

    preview = _preview_for_direction(direction, trade_generation=int(sess.get("trade_generation") or 26))
    save_preview(preview, root=paths["preview"])
    entry_link = setup_order_link_id(direction.base, "live-entry", generation=_ENTRY_LINK_GEN)
    sess["real_session_active"] = True
    sess["entry_submit_status"] = "ORDER_CONFIRMED"
    sess["entry_order_link_generation"] = _ENTRY_LINK_GEN
    sess["trade_generation"] = 26
    sess["primary_side"] = direction.primary_side
    sess["order_map"] = {LIVE_ENTRY_REF: {"order_id": "entry-oid-prod", "order_link_id": entry_link}}
    save_real_session(sess, root=paths["real_exec"])

    entry_applies = _ingest_execution_linear(
        engine,
        "prod-entry",
        link=entry_link,
        side=direction.entry_side,
        qty=_PRIMARY_QTY,
        price=_ENTRY_FILL,
        idx=direction.entry_idx,
        order_id="entry-oid-prod",
    )
    assert "applied" in entry_applies, entry_applies
    assert "stale_trade_generation" not in entry_applies
    st_entry = engine.ensure_setup(_SYM, direction.base)
    if direction.primary_side == "long":
        assert st_entry.accounting.long_qty == Decimal(_PRIMARY_QTY)
    else:
        assert st_entry.accounting.short_qty == Decimal(_PRIMARY_QTY)

    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or dict(sess)
    book = _exchange_book(direction)
    _sync_mock_exchange_from_book(om, book, direction, entry_avg=_ENTRY_FILL)
    entry_recon = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=sess,
        ledger=st_entry.accounting,
        applied_execution_ids=["prod-entry"],
        executor=om,
    )
    save_real_session(sess, root=paths["real_exec"])
    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or dict(sess)
    _assert_reconcile_confirmed(entry_recon, sess=sess)
    sess["hedge_lifecycle_p1hfg"] = {
        "schema": "p1hfg_v1",
        "hedge_state": "HEDGE_PREPARED",
        "hedge_cum_filled_qty": "0",
        "blockers": [],
    }
    save_real_session(sess, root=paths["real_exec"])
    preview["exchange_snapshot_ref"] = {
        **(preview.get("exchange_snapshot_ref") or {}),
        **book,
        "variant": "B",
        "last_price": "0.04850",
        "mark_price": "0.04850",
    }
    prep_rebuild = rebuild_order_preparation(
        preview,
        body={
            "_session_doc_for_order_links": sess,
            "readiness_variant": "B",
            "primary_side": direction.primary_side,
            "preparation_mode": "full_hedge",
            "exchange_snapshot": {
                "variant": "B",
                **book,
                "open_orders": [],
                "last_price": "0.04850",
                "mark_price": "0.04850",
            },
        },
    )
    assert prep_rebuild.get("ok") is True, prep_rebuild
    assert preview.get("prepared_orders"), prep_rebuild

    acct = accounting_for_order_functions(sess, engine.ensure_setup(_SYM, direction.base).accounting)

    from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession

    save_preview(preview, root=paths["preview"])

    real_sess = HlmLiveRealSession.open(
        _SYM, sid, preview_root=paths["preview"]
    )
    real_sess.executor = ex

    def _submit_hedge(live_line_ref: str) -> dict:
        return real_sess.submit_line_order(
            live_line_ref=live_line_ref,
            body={"readiness_variant": "B"},
            _strategy_automatic_tick=True,
        )

    book_pre = _exchange_book(direction)
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _snapshot_worker_owned_session_fields,
        _persist_owned_session_field_delta,
        _P1HFG_WORKER_OWNED_SESSION_KEYS,
    )

    before_hedge = _snapshot_worker_owned_session_fields(sess)

    hedge_open = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=sid,
        setup_id=direction.base,
        preview=preview,
        session_doc=sess,
        accounting=acct,
        executor=om,
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: book_pre,
        submit_hedge_fn=_submit_hedge,
        submit_tp_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
    )
    _persist_owned_session_field_delta(
        _SYM,
        sid,
        before=before_hedge,
        after=sess,
        keys=_P1HFG_WORKER_OWNED_SESSION_KEYS,
    )

    hedge_creates = [b for p, b in om.posts if p.endswith("/order/create") and b.get("triggerPrice")]
    assert hedge_creates, (hedge_open.get("reason"), hedge_open.get("gate"), preview.get("prepared_orders"))
    assert len(hedge_creates) == 1, hedge_creates

    hedge_body = hedge_creates[0]

    assert hedge_body["side"] == direction.hedge_side
    assert int(hedge_body["positionIdx"]) == direction.hedge_idx
    assert Decimal(str(hedge_body["qty"])) == Decimal(_HEDGE_QTY)

    sess = load_real_session(
        _SYM, sid, root=paths["real_exec"]
    ) or {}

    mapped = (sess.get("order_map") or {}).get(_HEDGE_REF) or {}

    assert mapped.get("order_id"), sess
    assert mapped.get("order_link_id"), mapped

    hedge_oid = str(mapped["order_id"])
    hedge_link = str(mapped["order_link_id"])

    assert hedge_link == str(hedge_body.get("orderLinkId") or "")

    print("ORDER_BODY:", hedge_body)
    print("PERSISTED_ORDER:", mapped)

    state_before_fill = derive_hlm_main_state(sess, open_orders=om.fetch_open_orders(_SYM))

    print("===== STATE ROOT CAUSE =====")
    print("DISPATCH_RESULT:", hedge_open)
    print("SESSION_LIFECYCLE:", sess.get("hedge_lifecycle_p1hfg"))
    print("SESSION_MAIN_STATE:", sess.get("hlm_main_state"))
    print("SESSION_SUBSTATES:", sess.get("hlm_order_substates"))
    print("SESSION_ORDER_MAP:", sess.get("order_map"))
    print("SESSION_PENDING_INTENT:", sess.get("pending_intent"))
    print("SESSION_POSITION_AUTHORITY:", sess.get("position_authority"))
    print("CONFIRMED_POSITION:", sess.get("confirmed_position_snapshot"))
    print("OPEN_ORDERS:", om.fetch_open_orders(_SYM))
    print("DERIVED_STATE:", state_before_fill)
    print("EXPECTED_STATE:", direction.state_before_hedge_fill)
    print("===== END STATE ROOT CAUSE =====")


    print("PERSISTED_STATE:", state_before_fill.get("main_state"))

    before_repeat = _snapshot_worker_owned_session_fields(sess)

    repeat = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=sid,
        setup_id=direction.base,
        preview=preview,
        session_doc=sess,
        accounting=acct,
        executor=om,
        open_orders=om.fetch_open_orders(_SYM),
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: book_pre,
        submit_hedge_fn=_submit_hedge,
        submit_tp_fn=lambda **kw: {
            "ok": True,
            "actual_exchange_writes": 0,
        },
    )

    _persist_owned_session_field_delta(
        _SYM,
        sid,
        before=before_repeat,
        after=sess,
        keys=_P1HFG_WORKER_OWNED_SESSION_KEYS,
    )

    assert not repeat.get("execution_fault"), repeat

    repeated_creates = [
        b for p, b in om.posts
        if p.endswith("/order/create") and b.get("triggerPrice")
    ]

    assert len(repeated_creates) == 1, repeated_creates

    sess = load_real_session(
        _SYM, sid, root=paths["real_exec"]
    ) or {}

    repeated_mapping = (sess.get("order_map") or {}).get(_HEDGE_REF) or {}

    assert repeated_mapping.get("order_id") == hedge_oid
    assert repeated_mapping.get("order_link_id") == hedge_link

    print("DUPLICATE_HEDGE_PROTECTION: PASS")
    print("STATE_AFTER_REPEAT:", derive_hlm_main_state(sess, open_orders=om.fetch_open_orders(_SYM)))
    assert state_before_fill.get("main_state") == direction.state_before_hedge_fill

    book_hedge = _exchange_book(direction)
    if direction.primary_side == "long":
        om._short = Decimal(_HEDGE_QTY)
    else:
        om._long = Decimal(_HEDGE_QTY)
    hedge_applies = _ingest(
        engine,
        "prod-hedge",
        link=hedge_link,
        side=direction.hedge_side,
        qty=_HEDGE_QTY,
        price=_HEDGE_FILL,
        idx=direction.hedge_idx,
        order_id=hedge_oid,
    )
    assert "stale_trade_generation" not in hedge_applies
    st_post = engine.ensure_setup(_SYM, direction.base)
    if direction.primary_side == "long":
        assert st_post.accounting.short_qty == Decimal(_HEDGE_QTY)
    else:
        assert st_post.accounting.long_qty == Decimal(_HEDGE_QTY)

    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or sess
    book_filled = _exchange_book(direction, hedge_filled=True)
    _sync_mock_exchange_from_book(
        om,
        book_filled,
        direction,
        entry_avg=_ENTRY_FILL,
        hedge_avg=_HEDGE_FILL,
    )
    hedge_recon = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=sess,
        ledger=st_post.accounting,
        applied_execution_ids=["prod-hedge"],
        executor=om,
    )
    save_real_session(sess, root=paths["real_exec"])
    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or dict(sess)
    _assert_reconcile_confirmed(hedge_recon, sess=sess)
    lc = dict(sess.get("hedge_lifecycle_p1hfg") or {})
    lc["hedge_state"] = "HEDGE_FILLED"
    lc["hedge_cum_filled_qty"] = _HEDGE_QTY
    sess["hedge_lifecycle_p1hfg"] = lc
    save_real_session(sess, root=paths["real_exec"])
    state_after_hedge = derive_hlm_main_state(sess, open_orders=om.fetch_open_orders(_SYM))
    assert state_after_hedge.get("main_state") == S5_HEDGE_CONFIRMED

    from hlm.observability.context import ObservabilityContext, observability_context_scope
    posts_before = len(om.posts)
    with observability_context_scope(
        ObservabilityContext(
            correlation_id=f"tg25-partial-tp-{direction.label}",
            symbol=_SYM,
            live_setup_id=sid,
            trade_generation=int(sess.get("trade_generation") or 0),
        )
    ):
        p1_tp = process_p1hfg_tick(
            symbol=_SYM,
            live_setup_id=sid,
            setup_id=direction.base,
            preview=preview,
            session_doc=sess,
            accounting=accounting_for_order_functions(sess, st_post.accounting),
            executor=om,
            open_orders=om.fetch_open_orders(_SYM),
            open_orders_snapshot_ok=True,
            fresh_positions_fn=lambda **kw: book_filled,
            submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
            submit_tp_fn=lambda **kw: ex.submit_trading_stop_prep(kw["prep"], symbol=_SYM, setup_id=direction.base),
        )
    partial_posts = [
        b for p, b in om.posts[posts_before:] if "/position/trading-stop" in p and b.get("tpslMode") == "Partial"
    ]
    assert partial_posts, p1_tp
    assert state_after_hedge.get("main_state") != S4_HEDGE_PENDING


def test_post_fill_reconcile_blocks_mismatch_then_resolves_with_aligned_rest(
    tg25_integrated_env,
) -> None:
    """Mismatched mock REST blocks dependent writes; aligned REST clears via canonical reconcile."""
    _paths, _worker_dir, direction, _log_root = tg25_integrated_env
    sid = f"{direction.base}-live"
    om = _Tg14OM()
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, direction.base)
    st.recorded_trade_generation = 26

    sess = {
        "symbol": _SYM,
        "live_setup_id": sid,
        "trade_generation": 26,
        "primary_side": direction.primary_side,
        "real_session_active": True,
    }
    book = _exchange_book(direction)
    if direction.primary_side == "long":
        st.accounting.long_qty = Decimal(_PRIMARY_QTY)
    else:
        st.accounting.short_qty = Decimal(_PRIMARY_QTY)

    om._long = Decimal("0")
    om._short = Decimal("0")
    bad = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=sess,
        ledger=st.accounting,
        applied_execution_ids=["mismatch-probe"],
        executor=om,
        max_attempts=1,
    )
    assert bad.get("ok") is False
    assert dependent_position_writes_blocked(sess)

    _sync_mock_exchange_from_book(om, book, direction, entry_avg=_ENTRY_FILL)
    good = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=sess,
        ledger=st.accounting,
        applied_execution_ids=["mismatch-resolve"],
        executor=om,
        max_attempts=1,
    )
    _assert_reconcile_confirmed(good, sess=sess)


def test_tg97_emergency_lock_persistence_integrated(tg25_integrated_env) -> None:
    paths, worker_dir, direction, _log_root = tg25_integrated_env
    sid = f"{direction.base}-live"
    om = _Tg14OM()
    ex = HlmLiveRealExecutor(order_manager=om)

    worker_dir.joinpath(f"ledger_{direction.base}.json").write_text(
        json.dumps(
            {
                "setup_id": direction.base,
                "symbol": _SYM,
                "trade_generation": 25,
                "fills": [
                    {
                        "execution_id": "exec-hist-25",
                        "order_link_id": f"{direction.base}|live-entry|tg25",
                        "action": direction.primary_open_action,
                        "side": direction.stale_fill_side,
                        "positionIdx": direction.stale_fill_idx,
                        "qty": _PRIMARY_QTY,
                        "fill_price": "0.12",
                        "timestamp": "2026-12-15T15:00:00Z",
                        "data_source": "WORKER",
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    flat = {
        "symbol": _SYM,
        "live_setup_id": sid,
        "trade_generation": 1,
        "entry_order_link_generation": _ENTRY_LINK_GEN,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "real_session_active": False,
        "pending_entry_session_active": False,
        "primary_side": direction.primary_side,
    }
    flat["emergency_lock"] = True
    print("TG97_DIRECTION=" + direction.primary_side)
    save_real_session(flat, root=paths["real_exec"])
    persisted_before = load_real_session(
        _SYM, sid, root=paths["real_exec"]
    ) or {}
    assert persisted_before.get("emergency_lock") is True
    preview = _preview_for_direction(direction, trade_generation=1)
    save_preview(preview, root=paths["preview"])

    clean = prepare_automatic_clean_start_for_real_trade(
        flat,
        preview,
        symbol=_SYM,
        live_setup_id=sid,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=om,
    )
    assert clean.get("applied") is True, clean
    from research_charts.hlm_live_real_clean_start_v1 import (
        capture_clean_start_disk_observation_anchor,
        persist_automatic_clean_start_session,
    )
    from research_charts.hlm_worker_engine_v1 import synchronize_worker_trade_generation_for_new_entry

    anchor = capture_clean_start_disk_observation_anchor(
        flat,
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )
    prior = persist_automatic_clean_start_session(
        dict(clean["session"]),
        symbol=_SYM,
        live_setup_id=sid,
        cleared_fields=list(clean.get("cleared_fields") or []),
        root=paths["real_exec"],
        preflight_anchor=anchor,
        worker_sync_pending_commit=True,
    )
    persisted_after = load_real_session(
        _SYM, sid, root=paths["real_exec"]
    ) or {}
    assert "emergency_lock" not in persisted_after, (
        "TG97_PERSISTED_EMERGENCY_LOCK"
    )
    assert "emergency_lock" not in prior

    sync = synchronize_worker_trade_generation_for_new_entry(
        prior,
        symbol=_SYM,
        live_setup_id=sid,
        executor=om,
    )
    assert sync.get("ok"), sync
    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or {}
    assert int(sess.get("trade_generation") or 0) == 26
    assert "emergency_lock" not in sess

    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, direction.base)
    assert st.recorded_trade_generation == 26
    assert st.accounting.long_qty == Decimal("0")
    assert st.accounting.short_qty == Decimal("0")

    preview = _preview_for_direction(direction, trade_generation=int(sess.get("trade_generation") or 26))
    save_preview(preview, root=paths["preview"])
    entry_link = setup_order_link_id(direction.base, "live-entry", generation=_ENTRY_LINK_GEN)
    sess["real_session_active"] = True
    sess["entry_submit_status"] = "ORDER_CONFIRMED"
    sess["entry_order_link_generation"] = _ENTRY_LINK_GEN
    sess["trade_generation"] = 26
    sess["primary_side"] = direction.primary_side
    sess["order_map"] = {LIVE_ENTRY_REF: {"order_id": "entry-oid-prod", "order_link_id": entry_link}}
    save_real_session(sess, root=paths["real_exec"])

    entry_applies = _ingest_execution_linear(
        engine,
        "prod-entry",
        link=entry_link,
        side=direction.entry_side,
        qty=_PRIMARY_QTY,
        price=_ENTRY_FILL,
        idx=direction.entry_idx,
        order_id="entry-oid-prod",
    )
    assert "applied" in entry_applies, entry_applies
    assert "stale_trade_generation" not in entry_applies
    st_entry = engine.ensure_setup(_SYM, direction.base)
    if direction.primary_side == "long":
        assert st_entry.accounting.long_qty == Decimal(_PRIMARY_QTY)
    else:
        assert st_entry.accounting.short_qty == Decimal(_PRIMARY_QTY)

    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or dict(sess)
    book = _exchange_book(direction)
    _sync_mock_exchange_from_book(om, book, direction, entry_avg=_ENTRY_FILL)
    entry_recon = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=sess,
        ledger=st_entry.accounting,
        applied_execution_ids=["prod-entry"],
        executor=om,
    )
    save_real_session(sess, root=paths["real_exec"])
    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or dict(sess)
    _assert_reconcile_confirmed(entry_recon, sess=sess)
    sess["hedge_lifecycle_p1hfg"] = {
        "schema": "p1hfg_v1",
        "hedge_state": "HEDGE_PREPARED",
        "hedge_cum_filled_qty": "0",
        "blockers": [],
    }
    save_real_session(sess, root=paths["real_exec"])
    preview["exchange_snapshot_ref"] = {
        **(preview.get("exchange_snapshot_ref") or {}),
        **book,
        "variant": "B",
        "last_price": "0.04850",
        "mark_price": "0.04850",
    }
    prep_rebuild = rebuild_order_preparation(
        preview,
        body={
            "_session_doc_for_order_links": sess,
            "readiness_variant": "B",
            "primary_side": direction.primary_side,
            "preparation_mode": "full_hedge",
            "exchange_snapshot": {
                "variant": "B",
                **book,
                "open_orders": [],
                "last_price": "0.04850",
                "mark_price": "0.04850",
            },
        },
    )
    assert prep_rebuild.get("ok") is True, prep_rebuild
    assert preview.get("prepared_orders"), prep_rebuild

    acct = accounting_for_order_functions(sess, engine.ensure_setup(_SYM, direction.base).accounting)

    def _submit_hedge(live_line_ref: str) -> dict:
        prep = next(p for p in preview["prepared_orders"] if p.get("live_line_ref") == live_line_ref)
        return ex.submit_prepared_order(prep, symbol=_SYM, setup_id=direction.base)

    book_pre = _exchange_book(direction)
    hedge_open = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=sid,
        setup_id=direction.base,
        preview=preview,
        session_doc=sess,
        accounting=acct,
        executor=om,
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: book_pre,
        submit_hedge_fn=_submit_hedge,
        submit_tp_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
    )
    hedge_creates = [b for p, b in om.posts if p.endswith("/order/create") and b.get("triggerPrice")]
    assert hedge_creates, (hedge_open.get("reason"), hedge_open.get("gate"), preview.get("prepared_orders"))
    hedge_body = hedge_creates[-1]
    hedge_oid = str(hedge_body.get("orderId") or "hedge-oid-prod")
    hedge_link = str(hedge_body.get("orderLinkId") or "")
    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or sess
    sess.setdefault("order_map", {})[_HEDGE_REF] = {"order_id": hedge_oid, "order_link_id": hedge_link}
    lc = dict(sess.get("hedge_lifecycle_p1hfg") or {})
    lc.update(
        {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": hedge_oid,
            "hedge_order_link_id": hedge_link,
        }
    )
    sess["hedge_lifecycle_p1hfg"] = lc
    save_real_session(sess, root=paths["real_exec"])

    state_before_fill = derive_hlm_main_state(sess, open_orders=om.fetch_open_orders(_SYM))
    assert state_before_fill.get("main_state") == direction.state_before_hedge_fill

    book_hedge = _exchange_book(direction)
    if direction.primary_side == "long":
        om._short = Decimal(_HEDGE_QTY)
    else:
        om._long = Decimal(_HEDGE_QTY)
    hedge_applies = _ingest(
        engine,
        "prod-hedge",
        link=hedge_link,
        side=direction.hedge_side,
        qty=_HEDGE_QTY,
        price=_HEDGE_FILL,
        idx=direction.hedge_idx,
        order_id=hedge_oid,
    )
    assert "stale_trade_generation" not in hedge_applies
    st_post = engine.ensure_setup(_SYM, direction.base)
    if direction.primary_side == "long":
        assert st_post.accounting.short_qty == Decimal(_HEDGE_QTY)
    else:
        assert st_post.accounting.long_qty == Decimal(_HEDGE_QTY)

    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or sess
    book_filled = _exchange_book(direction, hedge_filled=True)
    _sync_mock_exchange_from_book(
        om,
        book_filled,
        direction,
        entry_avg=_ENTRY_FILL,
        hedge_avg=_HEDGE_FILL,
    )
    hedge_recon = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=sid,
        session_doc=sess,
        ledger=st_post.accounting,
        applied_execution_ids=["prod-hedge"],
        executor=om,
    )
    save_real_session(sess, root=paths["real_exec"])
    sess = load_real_session(_SYM, sid, root=paths["real_exec"]) or dict(sess)
    _assert_reconcile_confirmed(hedge_recon, sess=sess)
    lc = dict(sess.get("hedge_lifecycle_p1hfg") or {})
    lc["hedge_state"] = "HEDGE_FILLED"
    lc["hedge_cum_filled_qty"] = _HEDGE_QTY
    sess["hedge_lifecycle_p1hfg"] = lc
    save_real_session(sess, root=paths["real_exec"])
    state_after_hedge = derive_hlm_main_state(sess, open_orders=om.fetch_open_orders(_SYM))
    assert state_after_hedge.get("main_state") == S5_HEDGE_CONFIRMED

    from hlm.observability.context import ObservabilityContext, observability_context_scope
    posts_before = len(om.posts)
    with observability_context_scope(
        ObservabilityContext(
            correlation_id=f"tg25-partial-tp-{direction.label}",
            symbol=_SYM,
            live_setup_id=sid,
            trade_generation=int(sess.get("trade_generation") or 0),
        )
    ):
        p1_tp = process_p1hfg_tick(
            symbol=_SYM,
            live_setup_id=sid,
            setup_id=direction.base,
            preview=preview,
            session_doc=sess,
            accounting=accounting_for_order_functions(sess, st_post.accounting),
            executor=om,
            open_orders=om.fetch_open_orders(_SYM),
            open_orders_snapshot_ok=True,
            fresh_positions_fn=lambda **kw: book_filled,
            submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
            submit_tp_fn=lambda **kw: ex.submit_trading_stop_prep(kw["prep"], symbol=_SYM, setup_id=direction.base),
        )
    partial_posts = [
        b for p, b in om.posts[posts_before:] if "/position/trading-stop" in p and b.get("tpslMode") == "Partial"
    ]
    assert partial_posts, p1_tp
    assert state_after_hedge.get("main_state") != S4_HEDGE_PENDING
