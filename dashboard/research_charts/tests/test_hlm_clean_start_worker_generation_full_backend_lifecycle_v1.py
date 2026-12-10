"""Clean-start worker trade_generation sync + production-equivalent backend lifecycle (mock transport)."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from order_engine.canonical import BybitOrderManager
from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED, accounting_for_order_functions
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_clean_start_v1 import prepare_automatic_clean_start_for_real_trade
from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_initial_long_tp_sync
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_logical_order_link_v1 import resolve_order_link_generation
from research_charts.hlm_order_ownership_v1 import compact_order_link_id, setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_INITIAL_LONG_TP_SETUP_COMPLETION, evaluate_trade_coordinator
from research_charts.hlm_worker_engine_v1 import (
    HlmWorkerEngine,
    reconcile_stale_worker_accounting_before_new_entry,
    synchronize_worker_trade_generation_for_new_entry,
)
from research_charts.hlm_worker_status_v1 import worker_data_dir

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_HEDGE_REF = "ll-tg14-hedge"
_ENTRY_FILL = "0.04786"
_INITIAL_TP = "0.04810"
_HEDGE_FILL = "0.04791"
_LONG_QTY = "500"
_SHORT_QTY = "250"
_DOGE = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


class _Tg14OM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []
        self._long = Decimal("0")
        self._short = Decimal("0")
        self._long_avg = "0"
        self._short_avg = "0"
        self._open: list[dict] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else dict(body)
        self.posts.append((path, data))
        if path.endswith("/order/create"):
            oid = f"oid-{len(self.posts)}"
            row = {**data, "orderId": oid, "orderStatus": "Untriggered" if data.get("triggerPrice") else "Filled"}
            if data.get("triggerPrice"):
                self._open.append(row)
            if str(data.get("side")) == "Buy" and not data.get("triggerPrice"):
                self._long = Decimal(str(data.get("qty") or "0"))
                self._long_avg = _ENTRY_FILL
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid, "orderLinkId": data.get("orderLinkId")}}
        if path.endswith("/position/trading-stop"):
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def reconcile_positions(self, symbol: str):
        return {
            "ok": True,
            "positions": [
                {
                    "symbol": symbol.upper(),
                    "positionIdx": 1,
                    "size": format(self._long, "f"),
                    "avgPrice": self._long_avg if self._long > 0 else "0",
                    "side": "Buy" if self._long > 0 else "",
                },
                {
                    "symbol": symbol.upper(),
                    "positionIdx": 2,
                    "size": format(self._short, "f"),
                    "avgPrice": self._short_avg if self._short > 0 else "0",
                    "side": "Sell" if self._short > 0 else "",
                },
            ],
            "actual_exchange_writes": 0,
        }

    def fetch_open_orders(self, symbol, category="linear"):
        return list(self._open)

    def fetch_order_history(self, symbol, category="linear", order_id=None, order_link_id=None, limit=5):
        if order_id:
            return [{"orderId": order_id, "orderStatus": "Filled", "cumExecQty": _LONG_QTY, "avgPrice": _ENTRY_FILL}]
        return []


def _ws_pair(
    exec_id: str,
    *,
    link: str,
    side: str,
    qty: str,
    price: str,
    idx: int,
    order_id: str | None = None,
) -> list[dict]:
    base = {
        "symbol": _SYM,
        "execId": exec_id,
        "orderId": order_id or f"ord-{exec_id}",
        "orderLinkId": link,
        "side": side,
        "execQty": qty,
        "execPrice": price,
        "execType": "Trade",
        "execTime": str(int(time.time() * 1000)),
        "execFee": "0.01",
        "positionIdx": idx,
    }
    return [
        {"topic": "execution.fast.linear", "data": [dict(base)]},
        {"topic": "execution.linear", "data": [dict(base)]},
    ]


def _flat_session(*, trade_generation: int = 13, entry_gen: int = 48) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_generation,
        "entry_order_link_generation": entry_gen,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "entry_terminal_outcome": "position_flat_externally",
        "real_session_active": False,
        "pending_entry_session_active": False,
        "terminal_entry_records": [{"outcome": "position_flat_externally"}],
    }


def _preview(*, trade_generation: int = 13) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 14,
        "trade_generation": trade_generation,
        "strategy": {
            "planned_long_qty": _LONG_QTY,
            "entry_type": "Market",
            "preparation_mode": "full_hedge",
            "max_hedge_pct": 50,
            "initial_long_tp_price": _INITIAL_TP,
            "exit_phase": "initial",
        },
        "action_lines": [
            {
                "live_line_ref": _HEDGE_REF,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04769",
                "sim_drawing_id": "d-h",
            }
        ],
        "order_plan": [],
        "exchange_snapshot_ref": {
            "symbol": _SYM,
            "last_price": "0.04790",
            "mark_price": "0.04790",
            "long_qty": "0",
            "short_qty": "0",
        },
    }


def _seed_worker_ledger(*, trade_generation: int) -> None:
    path = worker_data_dir() / f"ledger_{_BASE}.json"
    path.write_text(
        json.dumps(
            {"setup_id": _BASE, "symbol": _SYM, "trade_generation": trade_generation, "fills": []},
            indent=2,
        ),
        encoding="utf-8",
    )


def _ingest(engine: HlmWorkerEngine, exec_id: str, **kw) -> list[str]:
    results: list[str] = []
    for msg in _ws_pair(exec_id, **{k: v for k, v in kw.items() if k != "order_id"}):
        if "order_id" in kw:
            for row in msg.get("data") or []:
                row["orderId"] = kw["order_id"]
        for row in engine.ingest_ws_message(msg):
            results.append(str(row.get("applied") or row.get("status")))
    return results


@pytest.fixture
def tg14_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "tg14")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path = lambda: paths["ud"] / "hlm_symbol_setups.json"
    (paths["ud"] / "hlm_symbol_setups.json").write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    persist_initial_long_tp(hedge_setup_id=_BASE, symbol=_SYM, price=Decimal(_INITIAL_TP))
    yield paths


def _patch_session_start(monkeypatch, om: _Tg14OM, paths: dict):
    from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot

    ex = HlmLiveRealExecutor(order_manager=om)
    loader = lambda **k: om  # noqa: E731
    monkeypatch.setattr("research_charts.hlm_canonical_order_manager_v1.load_canonical_order_manager", loader)
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealExecutor", lambda *a, **k: ex)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.HlmLiveRealExecutor", lambda *a, **k: ex)
    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.load_canonical_order_manager", loader)

    def _snap_flat():
        return LiveExchangeSnapshot(
            symbol=_SYM,
            data_source="TEST",
            variant="A",
            long_qty=Decimal("0"),
            short_qty=Decimal("0"),
            long_avg=None,
            short_avg=None,
            planned_q0=Decimal(_LONG_QTY),
            open_orders=[],
        )

    from research_charts.hlm_live_exchange_snapshot_v1 import snapshot_from_dict

    def _snap_for_preview(preview, body):
        payload = body or {}
        if payload.get("exchange_snapshot"):
            strat = dict((preview or {}).get("strategy") or {})
            return snapshot_from_dict(
                dict(payload["exchange_snapshot"]),
                symbol=str((preview or {}).get("symbol") or _SYM),
                planned_q0=Decimal(str(strat.get("planned_long_qty") or _LONG_QTY)),
            )
        ref = dict((preview or {}).get("exchange_snapshot_ref") or {})
        if Decimal(str(ref.get("long_qty") or "0")) > 0:
            return snapshot_from_dict(ref, symbol=_SYM, planned_q0=Decimal(_LONG_QTY))
        return _snap_flat()

    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        _snap_for_preview,
    )
    monkeypatch.setattr(HlmLiveRealSession, "reconcile_exchange_snapshot", lambda self: _snap())
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    return ex


def test_scenario_a_stale_without_sync_then_fixed(tg14_env):
    """Reproduce tg14 stale_trade_generation; prove sync before entry prevents it."""
    paths = tg14_env
    _seed_worker_ledger(trade_generation=13)
    entry_link = setup_order_link_id(_BASE, "live-entry", generation=48)
    sess_stale = _flat_session(trade_generation=14, entry_gen=48)
    sess_stale["real_session_active"] = True
    save_real_session(sess_stale, root=paths["real_exec"])
    engine = HlmWorkerEngine()
    engine._require_full = True
    stale_results = _ingest(
        engine,
        "tg14-entry-stale",
        link=entry_link,
        side="Buy",
        qty=_LONG_QTY,
        price=_ENTRY_FILL,
        idx=1,
    )
    assert "stale_trade_generation" in stale_results
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.recorded_trade_generation == 13
    assert st.accounting.long_qty == Decimal("0")

    sess14 = _flat_session(trade_generation=14)
    sync = synchronize_worker_trade_generation_for_new_entry(
        sess14, symbol=_SYM, live_setup_id=_SID, executor=_Tg14OM()
    )
    assert sync.get("ok") is True
    assert sync.get("retired") is True
    engine_fresh = HlmWorkerEngine()
    engine_fresh._require_full = True
    st2 = engine_fresh.ensure_setup(_SYM, _BASE)
    engine_fresh._load_fills(st2)
    assert st2.recorded_trade_generation == 14
    active = dict(sess_stale)
    active["entry_submit_status"] = "ORDER_CONFIRMED"
    save_real_session(active, root=paths["real_exec"])

    fixed_results = _ingest(
        engine_fresh,
        "tg14-entry-fixed",
        link=entry_link,
        side="Buy",
        qty=_LONG_QTY,
        price=_ENTRY_FILL,
        idx=1,
    )
    assert "applied" in fixed_results or fixed_results[-1] == "applied"
    st3 = engine_fresh.ensure_setup(_SYM, _BASE)
    assert st3.accounting.long_qty == Decimal(_LONG_QTY)
    assert st3.accounting.long_avg == Decimal(_ENTRY_FILL)


def test_scenario_b_corrected_full_lifecycle_chronology(tg14_env, monkeypatch):
    """Backend path: clean start → entry → ledger → initial TP → hedge → post-hedge legs."""
    paths = tg14_env
    om = _Tg14OM()
    ex = _patch_session_start(monkeypatch, om, paths)
    timeline: list[tuple[str, dict]] = []

    save_real_session(_flat_session(trade_generation=13), root=paths["real_exec"])
    preview = _preview(trade_generation=13)
    save_preview(preview, root=paths["preview"])
    _seed_worker_ledger(trade_generation=13)

    clean = prepare_automatic_clean_start_for_real_trade(
        _flat_session(trade_generation=13),
        preview,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=om,
    )
    assert clean.get("applied") is True
    sess = clean["session"]
    assert int(sess["trade_generation"]) == 14
    preview = dict(preview)
    preview["trade_generation"] = int(sess["trade_generation"])
    save_preview(preview, root=paths["preview"])
    timeline.append(("clean_start", {"session_tg": 14}))
    save_real_session(sess, root=paths["real_exec"])

    st = HlmWorkerEngine().ensure_setup(_SYM, _BASE)
    assert st.recorded_trade_generation == 14

    entry_gen = 49
    entry_link = setup_order_link_id(_BASE, "live-entry", generation=entry_gen)
    sess["real_session_active"] = True
    sess["entry_submit_status"] = "ORDER_CONFIRMED"
    sess["entry_order_link_generation"] = entry_gen
    save_real_session(sess, root=paths["real_exec"])
    engine = HlmWorkerEngine()
    engine._require_full = True
    applies = _ingest(engine, "b-long", link=entry_link, side="Buy", qty=_LONG_QTY, price=_ENTRY_FILL, idx=1)
    timeline.append(("entry_ws", {"apply": applies, "ledger_long": str(engine.ensure_setup(_SYM, _BASE).accounting.long_qty)}))
    assert Decimal(str(engine.ensure_setup(_SYM, _BASE).accounting.long_qty)) == Decimal(_LONG_QTY)

    sess = load_real_session(_SYM, _SID, root=paths["real_exec"]) or dict(sess)
    sess["order_map"] = {LIVE_ENTRY_REF: {"order_id": "d2b9a2ba", "order_link_id": entry_link}}
    sess["confirmed_entry_fill_price"] = _ENTRY_FILL
    sess["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 14,
        "long_qty": _LONG_QTY,
        "short_qty": "0",
        "long_avg": _ENTRY_FILL,
        "short_avg": None,
        "ledger_revision": engine.ensure_setup(_SYM, _BASE).accounting.ledger_revision,
    }
    om._long = Decimal(_LONG_QTY)
    om._long_avg = _ENTRY_FILL
    sess["position_authority"] = {
        "trade_generation": 14,
        "long_state": "CONFIRMED_ACTIVE",
        "observed_rest_long_qty": _LONG_QTY,
        "long_avg_price": _ENTRY_FILL,
        "data_validity": "valid",
        "freshness": "fresh",
        "source": "rest_position_snapshot",
    }
    save_real_session(sess, root=paths["real_exec"])

    coord_bad = evaluate_trade_coordinator(
        session_doc=sess,
        symbol=_SYM,
        live_setup_id=_SID,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        preview=preview,
        open_orders=[],
    )
    allowed_bad = {r.get("action") for r in coord_bad.get("allowed_actions") or []}
    assert ACTION_INITIAL_LONG_TP_SETUP_COMPLETION not in allowed_bad

    acct = accounting_for_order_functions(sess, engine.ensure_setup(_SYM, _BASE).accounting)
    assert acct.long_qty == Decimal(_LONG_QTY)

    sess["hedge_lifecycle_p1hfg"] = {
        "schema": "p1hfg_v1",
        "hedge_state": "HEDGE_PREPARED",
        "hedge_cum_filled_qty": "0",
        "blockers": [],
    }
    save_real_session(sess, root=paths["real_exec"])
    preview["exchange_snapshot_ref"] = {
        **(preview.get("exchange_snapshot_ref") or {}),
        "long_qty": _LONG_QTY,
        "short_qty": "0",
        "variant": "B",
        "data_source": "TEST",
    }
    rebuild_order_preparation(
        preview,
        body={
            "_session_doc_for_order_links": sess,
            "readiness_variant": "B",
            "exchange_snapshot": {
                "variant": "B",
                "long_qty": _LONG_QTY,
                "short_qty": "0",
                "open_orders": [],
                "last_price": "0.04790",
                "mark_price": "0.04790",
            },
        },
    )
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    tp_plan = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=sess,
        preview=preview,
        ledger=acct,
        position_snapshot=SimpleNamespace(long_qty=Decimal(_LONG_QTY), short_qty=Decimal("0")),
        existing_legs={},
    )
    assert tp_plan.get("ok") is True
    tp_sync = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_BASE,
        accounting=tp_plan["accounting"],
        position_snapshot=SimpleNamespace(long_qty=Decimal(_LONG_QTY), short_qty=Decimal("0")),
        existing_legs={},
        live_setup_id=_SID,
        executor=ex,
        exit_levels=tp_plan.get("exit_levels"),
        sync_plan=tp_plan.get("sync_plan"),
        composite_exit_revision=tp_plan.get("composite_exit_revision"),
        session_doc=sess,
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    tp_posts = [b for p, b in om.posts if "/position/trading-stop" in p]
    timeline.append(("initial_tp", {"writes": tp_sync.get("actual_exchange_writes"), "tp_posts": tp_posts}))
    assert tp_posts and tp_posts[0].get("takeProfit") in (_INITIAL_TP, "0.0481")

    overlay_entry = build_real_market_entry_fill_overlay(symbol=_SYM, setup_id=_BASE, session=sess, preview=preview)
    timeline.append(("entry_overlay", {"present": overlay_entry is not None, "price": (overlay_entry or {}).get("price")}))

    hedge_gen = resolve_order_link_generation(sess, hedge_action="hedge_open_50", live_line_ref=_HEDGE_REF)
    assert hedge_gen == 14
    hedge_link = compact_order_link_id(_BASE, "hedge-open-50", generation=hedge_gen)
    assert hedge_link.endswith("g14")

    def _submit_hedge(live_line_ref: str) -> dict:
        prep = next(p for p in preview["prepared_orders"] if p.get("live_line_ref") == live_line_ref)
        return ex.submit_prepared_order(prep, symbol=_SYM, setup_id=_BASE)

    p1 = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=sess,
        accounting=acct,
        executor=om,
        open_orders=[],
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": _LONG_QTY, "short_qty": "0"},
        submit_hedge_fn=_submit_hedge,
        submit_tp_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
    )
    hedge_creates = [b for p, b in om.posts if p.endswith("/order/create") and b.get("triggerPrice")]
    timeline.append(("hedge_open", {"p1_reason": p1.get("reason"), "hedge_posts": hedge_creates}))
    assert hedge_creates
    posted_hedge_link = str(hedge_creates[-1].get("orderLinkId") or "")
    assert posted_hedge_link.endswith("g14")
    hedge_oid = str(hedge_creates[-1].get("orderId") or om._open[-1].get("orderId") or "hedge-oid-b")
    sess = load_real_session(_SYM, _SID, root=paths["real_exec"]) or dict(sess)
    sess.setdefault("order_map", {})[_HEDGE_REF] = {
        "order_id": hedge_oid,
        "order_link_id": posted_hedge_link,
    }
    lc = dict(sess.get("hedge_lifecycle_p1hfg") or {})
    lc.update(
        {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": hedge_oid,
            "hedge_order_link_id": posted_hedge_link,
            "hedge_cum_filled_qty": "0",
        }
    )
    sess["hedge_lifecycle_p1hfg"] = lc
    save_real_session(sess, root=paths["real_exec"])

    om._short = Decimal(_SHORT_QTY)
    om._short_avg = _HEDGE_FILL
    hedge_applies = _ingest(
        engine,
        "b-hedge",
        link=posted_hedge_link,
        side="Sell",
        qty=_SHORT_QTY,
        price=_HEDGE_FILL,
        idx=2,
        order_id=hedge_oid,
    )
    st_post = engine.ensure_setup(_SYM, _BASE)
    timeline.append(
        (
            "hedge_fill",
            {
                "apply": hedge_applies,
                "ledger": {
                    "long": format(st_post.accounting.long_qty, "f"),
                    "short": format(st_post.accounting.short_qty, "f"),
                    "worker_tg": st_post.recorded_trade_generation,
                },
            },
        )
    )
    assert st_post.accounting.short_qty == Decimal(_SHORT_QTY)
    assert st_post.recorded_trade_generation == 14

    evidence = {
        "session_trade_generation": sess["trade_generation"],
        "worker_recorded_trade_generation": st_post.recorded_trade_generation,
        "entry_apply": applies,
        "hedge_apply": hedge_applies,
        "ledger_long_avg": format(st_post.accounting.long_avg, "f"),
        "ledger_short_avg": format(st_post.accounting.short_avg, "f"),
        "initial_tp_payload": tp_posts[0] if tp_posts else None,
        "hedge_open_payload": hedge_creates[-1] if hedge_creates else None,
        "timeline": timeline,
    }
    assert evidence["worker_recorded_trade_generation"] == evidence["session_trade_generation"]
    # Chronological table for human review in assertion output
    assert len(timeline) >= 5, json.dumps(evidence, indent=2, default=str)


def test_scenario_c_three_consecutive_clean_starts(tg14_env):
    om = _Tg14OM()
    paths = tg14_env
    tg = 10
    for _ in range(3):
        sess = _flat_session(trade_generation=tg)
        preview = _preview(trade_generation=tg)
        _seed_worker_ledger(trade_generation=tg)
        next_tg = tg + 1
        clean = prepare_automatic_clean_start_for_real_trade(
            sess,
            preview,
            symbol=_SYM,
            live_setup_id=_SID,
            long_qty=Decimal("0"),
            short_qty=Decimal("0"),
            open_orders=[],
            executor=om,
        )
        assert clean.get("applied") is True
        assert int(clean["session"]["trade_generation"]) == next_tg
        st = HlmWorkerEngine().ensure_setup(_SYM, _BASE)
        assert st.recorded_trade_generation == next_tg
        link = compact_order_link_id(_BASE, "hedge-open-50", generation=next_tg)
        assert f"g{next_tg}" in link
        entry_gen = 40 + next_tg
        entry = setup_order_link_id(_BASE, "live-entry", generation=entry_gen)
        active = dict(clean["session"])
        active["real_session_active"] = True
        active["entry_order_link_generation"] = entry_gen
        active["entry_submit_status"] = "ORDER_CONFIRMED"
        save_real_session(active, root=paths["real_exec"])
        engine = HlmWorkerEngine()
        engine._require_full = True
        results = _ingest(engine, f"c-{tg}", link=entry, side="Buy", qty=_LONG_QTY, price=_ENTRY_FILL, idx=1)
        assert "applied" in results or results[-1] == "applied"
        tg = next_tg


def test_scenario_d_delayed_previous_generation_execution(tg14_env):
    paths = tg14_env
    _seed_worker_ledger(trade_generation=13)
    sync = synchronize_worker_trade_generation_for_new_entry(
        _flat_session(trade_generation=14),
        symbol=_SYM,
        live_setup_id=_SID,
        executor=_Tg14OM(),
    )
    assert sync.get("ok") is True
    engine = HlmWorkerEngine()
    engine._require_full = True
    entry14 = setup_order_link_id(_BASE, "live-entry", generation=50)
    active = _flat_session(trade_generation=14, entry_gen=50)
    active["real_session_active"] = True
    active["entry_submit_status"] = "ORDER_CONFIRMED"
    save_real_session(active, root=paths["real_exec"])
    _ingest(engine, "d-current", link=entry14, side="Buy", qty=_LONG_QTY, price=_ENTRY_FILL, idx=1)
    stale_hedge = compact_order_link_id(_BASE, "hedge-open-50", generation=13)
    active = load_real_session(_SYM, _SID, root=paths["real_exec"]) or active
    active["hedge_lifecycle_p1hfg"] = {
        "schema": "p1hfg_v1",
        "hedge_state": "HEDGE_PREPARED",
        "hedge_cum_filled_qty": "0",
    }
    save_real_session(active, root=paths["real_exec"])
    delay = _ingest(engine, "d-delayed", link=stale_hedge, side="Sell", qty=_SHORT_QTY, price=_HEDGE_FILL, idx=2)
    assert delay[-1] in ("stale_trade_generation", "stale_entry_link_generation")
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.accounting.short_qty == Decimal("0")
    assert st.accounting.long_qty == Decimal(_LONG_QTY)


def test_scenario_e_blocks_start_when_worker_sync_fails(tg14_env, monkeypatch):
    paths = tg14_env
    om = _Tg14OM()
    _patch_session_start(monkeypatch, om, paths)
    save_real_session(_flat_session(trade_generation=13), root=paths["real_exec"])
    save_preview(_preview(trade_generation=13), root=paths["preview"])
    _seed_worker_ledger(trade_generation=13)
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.worker_accounting_safe_to_retire",
        lambda *a, **k: False,
    )
    clean = prepare_automatic_clean_start_for_real_trade(
        _flat_session(trade_generation=13),
        _preview(trade_generation=13),
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=om,
    )
    assert clean.get("blocked") is True
    assert clean.get("stage") == "clean_start_worker_sync"
    assert len([p for p, b in om.posts if "/order/create" in p]) == 0

    blocked = reconcile_stale_worker_accounting_before_new_entry(
        _flat_session(trade_generation=14),
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=om,
    )
    assert blocked.get("blocked") is True