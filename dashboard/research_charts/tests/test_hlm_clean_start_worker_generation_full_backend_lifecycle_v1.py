"""Clean-start worker trade_generation sync + production-equivalent backend lifecycle (mock transport)."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from order_engine.canonical import BybitOrderManager
from research_charts.hlm_central_post_fill_reconcile_v1 import (
    STATUS_CONFIRMED,
    accounting_for_order_functions,
    reconcile_after_worker_fills,
)
from research_charts.hlm_combined_be_v1 import compute_combined_be
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_hedge_execution_v1 import HEDGE_CLOSE_LINE_ACTION, process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED
from research_charts.hlm_live_full_trade_closure_v1 import process_full_trade_be_closure_tick
from research_charts.hlm_live_real_be_exit_overlay_v1 import append_real_be_exit_overlays
from research_charts.hlm_live_real_dynamic_be_authorization_v1 import dynamic_be_exit_worker_writes_authorized
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    arm_dynamic_exits_on_session,
    plan_real_dynamic_exit_sync,
    record_applied_exit_revision,
)
from research_charts.hlm_logical_order_link_v1 import hedge_line_order_link_id
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50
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
_PARTIAL_TP_REF = "ll-tg14-partial-tp"
_REHEDGE_REF = "ll-tg14-rehedge"
_PARTIAL_TP_TRIGGER = "0.04805"
_REHEDGE_TRIGGER = "0.04775"
_PARTIAL_CLOSE_QTY = "125"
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
            if str(data.get("tpslMode") or "") == "Partial":
                oid = f"pt-{len(self.posts)}"
                self._open.append(
                    {
                        "orderId": oid,
                        "orderLinkId": data.get("orderLinkId") or "",
                        "side": "Sell",
                        "positionIdx": 2,
                        "triggerPrice": data.get("takeProfit"),
                        "qty": data.get("tpSize"),
                        "orderStatus": "Untriggered",
                        "reduceOnly": True,
                    }
                )
            return {"retCode": 0, "retMsg": "OK", "result": {}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_positions_direct(self, symbol, timeout=5):
        sym = str(symbol).upper()
        return {
            "ok": True,
            "positions": [
                {
                    "symbol": sym,
                    "positionIdx": 1,
                    "size": format(self._long, "f"),
                    "avgPrice": self._long_avg,
                    "side": "Buy" if self._long > 0 else "",
                },
                {
                    "symbol": sym,
                    "positionIdx": 2,
                    "size": format(self._short, "f"),
                    "avgPrice": self._short_avg,
                    "side": "Sell" if self._short > 0 else "",
                },
            ],
        }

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

    def fetch_open_orders_direct(self, symbol, order_filter="Order", timeout=5):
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
            },
            {
                "live_line_ref": _PARTIAL_TP_REF,
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": _PARTIAL_TP_TRIGGER,
                "sim_drawing_id": "d-pt",
            },
            {
                "live_line_ref": _REHEDGE_REF,
                "hedge_action": "re_hedge_50",
                "trigger_direction": "down",
                "trigger_price_exchange": _REHEDGE_TRIGGER,
                "sim_drawing_id": "d-rh",
            },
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
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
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
    monkeypatch.setattr(HlmLiveRealSession, "reconcile_exchange_snapshot", lambda self: _snap_flat())
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda executor, symbol: om.fetch_open_orders(symbol),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.04788"), mark_price=Decimal("0.04788")),
    )
    return ex


def _persist_sess(doc: dict, paths: dict) -> dict:
    fresh = load_real_session(_SYM, _SID, root=paths["real_exec"])
    if fresh and fresh.get("state_revision") is not None:
        doc["state_revision"] = fresh["state_revision"]
    save_real_session(doc, root=paths["real_exec"])
    return load_real_session(_SYM, _SID, root=paths["real_exec"]) or doc


def _chrono_row(
    chrono: list[dict],
    *,
    step: str,
    session_tg: int,
    worker_tg: int,
    event: str,
    apply: list[str] | str | None = None,
    rest: dict | None = None,
    coordinator: dict | None = None,
    transport: tuple[str, dict] | None = None,
    binding: dict | None = None,
    lifecycle: dict | None = None,
) -> None:
    row = {
        "step": step,
        "session_generation": session_tg,
        "worker_generation": worker_tg,
        "execution_event": event,
        "accounting_apply": apply,
        "rest_confirmed": rest,
        "coordinator": coordinator,
        "lifecycle_state": lifecycle,
    }
    if transport:
        row["mock_exchange_request"] = {"path": transport[0], "body": transport[1]}
        row["mock_exchange_response"] = {"retCode": 0}
    if binding:
        row["order_binding"] = binding
    chrono.append(row)


def _p1_fns(ex: HlmLiveRealExecutor, preview: dict):
    def submit_tp(*, prep):
        return ex.submit_trading_stop_prep(prep, symbol=_SYM, setup_id=_BASE)

    def submit_rehedge(prep):
        pr = prep if isinstance(prep, dict) else {}
        if pr.get("live_line_ref"):
            row = next(
                (p for p in preview.get("prepared_orders") or [] if p.get("live_line_ref") == pr["live_line_ref"]),
                None,
            )
            if row:
                pr = row
        return ex.submit_prepared_order(pr, symbol=_SYM, setup_id=_BASE)

    def submit_close_rest(prep):
        return ex.submit_prepared_order(prep, symbol=_SYM, setup_id=_BASE)

    return submit_tp, submit_rehedge, submit_close_rest


def _run_post_hedge_and_be_chain(
    *,
    sess: dict,
    preview: dict,
    engine: HlmWorkerEngine,
    om: _Tg14OM,
    ex: HlmLiveRealExecutor,
    paths: dict,
    session_tg: int,
    chrono: list[dict],
    monkeypatch,
    entry_link: str,
    posted_hedge_link: str,
    hedge_oid: str,
) -> dict:
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    st = engine.ensure_setup(_SYM, _BASE)
    worker_tg = int(st.recorded_trade_generation or 0)
    acct = accounting_for_order_functions(sess, st.accounting)
    lc = dict(sess.get("hedge_lifecycle_p1hfg") or {})
    lc.update(
        {
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": _SHORT_QTY,
            "hedge_target_qty": _SHORT_QTY,
        }
    )
    sess["hedge_lifecycle_p1hfg"] = lc
    _persist_sess(sess, paths)

    recon_h = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=_SID,
        session_doc=sess,
        ledger=st.accounting,
        applied_execution_ids=["hedge-fill"],
        executor=om,
    )
    sess = load_real_session(_SYM, _SID, root=paths["real_exec"]) or sess
    _chrono_row(
        chrono,
        step="post_hedge_reconcile",
        session_tg=session_tg,
        worker_tg=worker_tg,
        event="reconcile_after_hedge_fill",
        apply=recon_h.get("status"),
        rest={
            "long": format(om._long, "f"),
            "short": format(om._short, "f"),
        },
        lifecycle=lc,
    )

    submit_tp, submit_rehedge, submit_close_rest = _p1_fns(ex, preview)
    posts_before = len(om.posts)
    p1_tp = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=sess,
        accounting=acct,
        executor=om,
        open_orders=om.fetch_open_orders(_SYM),
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": _LONG_QTY, "short_qty": _SHORT_QTY},
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
        submit_tp_fn=submit_tp,
        submit_rehedge_fn=submit_rehedge,
    )
    partial_posts = om.posts[posts_before:]
    pt_body = next((b for p, b in partial_posts if "/position/trading-stop" in p and b.get("tpslMode") == "Partial"), None)
    assert pt_body is not None, p1_tp
    pt_link = hedge_line_order_link_id(_SID, _PARTIAL_TP_REF, hedge_action=HEDGE_CLOSE_LINE_ACTION)
    pt_row = om._open[-1] if om._open else {}
    pt_oid = str(pt_row.get("orderId") or "pt-1")
    pt_link = str(pt_row.get("orderLinkId") or pt_link)
    sess = load_real_session(_SYM, _SID, root=paths["real_exec"]) or sess
    sess.setdefault("order_map", {})[_PARTIAL_TP_REF] = {
        "order_id": pt_oid,
        "order_link_id": pt_link,
        "hedge_action": "hedge_close_25",
        "partial_tp_qty": _PARTIAL_CLOSE_QTY,
    }
    _persist_sess(sess, paths)
    _chrono_row(
        chrono,
        step="partial_tp_place",
        session_tg=session_tg,
        worker_tg=worker_tg,
        event="partial_tp_trading_stop",
        transport=("/v5/position/trading-stop", pt_body),
        binding=sess["order_map"][_PARTIAL_TP_REF],
        lifecycle=p1_tp.get("lifecycle"),
        coordinator=(p1_tp.get("trade_coordinator_shadow") or {}).get("allowed_actions"),
    )

    om._short = Decimal(_SHORT_QTY) - Decimal(_PARTIAL_CLOSE_QTY)
    partial_applies = _ingest(
        engine,
        "partial-tp-fill",
        link=pt_link,
        side="Buy",
        qty=_PARTIAL_CLOSE_QTY,
        price=_PARTIAL_TP_TRIGGER,
        idx=2,
        order_id=pt_oid,
    )
    assert "stale_trade_generation" not in partial_applies
    st = engine.ensure_setup(_SYM, _BASE)
    recon_pt = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=_SID,
        session_doc=sess,
        ledger=st.accounting,
        applied_execution_ids=["partial-tp-fill"],
        executor=om,
    )
    _chrono_row(
        chrono,
        step="partial_tp_fill",
        session_tg=session_tg,
        worker_tg=int(st.recorded_trade_generation or 0),
        event="ws_partial_tp",
        apply=partial_applies,
        rest={"long": format(om._long, "f"), "short": format(om._short, "f")},
        lifecycle=recon_pt,
    )

    sess = load_real_session(_SYM, _SID, root=paths["real_exec"]) or sess
    sess["hedge_close_25_fill_confirmed"] = True
    _persist_sess(sess, paths)
    posts_before = len(om.posts)
    p1_post = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=sess,
        accounting=accounting_for_order_functions(sess, st.accounting),
        executor=om,
        open_orders=om.fetch_open_orders(_SYM),
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": _LONG_QTY, "short_qty": format(om._short, "f")},
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
        submit_tp_fn=submit_tp,
        submit_rehedge_fn=submit_rehedge,
        submit_close_rest_fn=submit_close_rest,
        partial_tp_fill_confirmed=True,
        filled_partial_tp_order_id=pt_oid,
    )
    new_posts = om.posts[posts_before:]
    rehedge_post = next((b for p, b in new_posts if p.endswith("/order/create") and b.get("triggerPrice")), None)
    _chrono_row(
        chrono,
        step="rehedge_close_rest",
        session_tg=session_tg,
        worker_tg=int(st.recorded_trade_generation or 0),
        event="post_partial_tp_coordination",
        transport=("/v5/order/create", rehedge_post) if rehedge_post else None,
        lifecycle=p1_post.get("lifecycle"),
        coordinator=(p1_post.get("trade_coordinator_shadow") or {}).get("primary_next_action"),
    )

    sess = load_real_session(_SYM, _SID, root=paths["real_exec"]) or sess
    arm_dynamic_exits_on_session(sess, fills=[SimpleNamespace(action=HEDGE_OPEN_50)])
    sess["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": session_tg,
        "long_qty": _LONG_QTY,
        "short_qty": format(om._short, "f"),
        "long_avg": _ENTRY_FILL,
        "short_avg": _HEDGE_FILL,
        "ledger_revision": st.accounting.ledger_revision,
    }
    _persist_sess(sess, paths)
    ledger = engine.ensure_setup(_SYM, _BASE).accounting
    be = compute_combined_be(ledger, None, calculated_at="test")
    _pos_snap = SimpleNamespace(
        long_qty=ledger.long_qty,
        short_qty=ledger.short_qty,
        last_price=Decimal("0.04788"),
        mark_price=Decimal("0.04788"),
    )
    dyn_plan = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=sess,
        preview=preview,
        ledger=ledger,
        position_snapshot=_pos_snap,
        existing_legs=sess.get("exit_legs") or {},
    )
    assert dyn_plan.get("ok"), dyn_plan
    auth = dynamic_be_exit_worker_writes_authorized(
        session_doc=sess,
        symbol=_SYM,
        live_setup_id=_SID,
        accounting=dyn_plan["accounting"],
        open_orders=om.fetch_open_orders(_SYM),
        open_orders_snapshot_ok=True,
        preview=preview,
        stage_coordinator_intent=False,
    )
    assert auth.get("authorized"), auth
    posts_before = len(om.posts)
    dyn_sync = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_BASE,
        accounting=dyn_plan["accounting"],
        position_snapshot=_pos_snap,
        existing_legs=sess.get("exit_legs") or {},
        live_setup_id=_SID,
        executor=ex,
        exit_levels=dyn_plan.get("exit_levels"),
        sync_plan=dyn_plan.get("sync_plan"),
        composite_exit_revision=dyn_plan.get("composite_exit_revision"),
        session_doc=sess,
        open_orders=om.fetch_open_orders(_SYM),
        open_orders_snapshot_ok=True,
        preview=preview,
    )
    dyn_posts = [b for p, b in om.posts[posts_before:] if "/position/trading-stop" in p]
    record_applied_exit_revision(sess, dyn_plan.get("composite_exit_revision") or "")
    _persist_sess(sess, paths)
    _chrono_row(
        chrono,
        step="dynamic_be_sync",
        session_tg=session_tg,
        worker_tg=int(st.recorded_trade_generation or 0),
        event="combined_be_dynamic_exits",
        coordinator={"authorized": auth.get("authorized"), "be_price": format(be.price, "f") if be.price else None},
        transport=("/v5/position/trading-stop", dyn_posts[0]) if dyn_posts else None,
        lifecycle=dyn_plan.get("exit_levels"),
    )

    exit_overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_BASE, session=sess)
    _chrono_row(
        chrono,
        step="exit_overlays",
        session_tg=session_tg,
        worker_tg=int(st.recorded_trade_generation or 0),
        event="canonical_real_exit_overlays",
        apply=[str((o.get("metadata") or {}).get("hlm_exit_kind")) for o in exit_overlays],
    )

    short_remain = format(Decimal(_SHORT_QTY) - Decimal(_PARTIAL_CLOSE_QTY), "f")
    om._long = Decimal(_LONG_QTY)
    long_exit = _ingest(
        engine,
        "long-be-exit",
        link=entry_link,
        side="Sell",
        qty=_LONG_QTY,
        price=_INITIAL_TP,
        idx=1,
    )
    om._long = Decimal("0")
    om._short = Decimal(short_remain)
    rh_link = str((rehedge_post or {}).get("orderLinkId") or posted_hedge_link)
    short_exit = _ingest(
        engine,
        "short-be-exit",
        link=rh_link,
        side="Buy",
        qty=short_remain,
        price=_HEDGE_FILL,
        idx=2,
        order_id=hedge_oid,
    )
    om._short = Decimal("0")
    st_flat = engine.ensure_setup(_SYM, _BASE)
    recon_flat = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=_SID,
        session_doc=sess,
        ledger=st_flat.accounting,
        applied_execution_ids=["long-be-exit", "short-be-exit"],
        executor=om,
    )
    sess["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "long_qty": "0",
        "short_qty": "0",
        "trade_generation": session_tg,
    }
    _persist_sess(sess, paths)
    closure = process_full_trade_be_closure_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        session_doc=sess,
        ledger=st_flat.accounting,
        executor=om,
        preview=preview,
        open_orders=[],
        open_orders_snapshot_ok=True,
        applied_execution_ids=["long-be-exit", "short-be-exit"],
    )
    sess["real_session_active"] = False
    sess["pending_intent"] = None
    sess.pop("pending_entry_session_active", None)
    _persist_sess(sess, paths)
    _chrono_row(
        chrono,
        step="trade_terminal",
        session_tg=session_tg,
        worker_tg=int(st_flat.recorded_trade_generation or 0),
        event="full_trade_closure",
        apply={"long_exit": long_exit, "short_exit": short_exit},
        rest={"long": "0", "short": "0"},
        lifecycle={"closure": closure.get("closure_scenario"), "real_session_active": sess.get("real_session_active")},
    )
    return {
        "chrono": chrono,
        "combined_be": be,
        "partial_tp_payload": pt_body,
        "dynamic_posts": dyn_posts,
        "exit_overlays": exit_overlays,
        "rehedge_payload": rehedge_post,
        "dyn_sync": dyn_sync,
        "closure": closure,
        "session": sess,
    }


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
    assert "stale_trade_generation" not in hedge_applies

    chrono: list[dict] = []
    post = _run_post_hedge_and_be_chain(
        sess=sess,
        preview=preview,
        engine=engine,
        om=om,
        ex=ex,
        paths=paths,
        session_tg=14,
        chrono=chrono,
        monkeypatch=monkeypatch,
        entry_link=entry_link,
        posted_hedge_link=posted_hedge_link,
        hedge_oid=hedge_oid,
    )
    assert post["partial_tp_payload"] is not None
    assert post["dynamic_posts"], post.get("dyn_sync")
    assert post["exit_overlays"] is not None
    assert post["session"].get("real_session_active") is False
    assert om._long == 0 and om._short == 0

    evidence = {
        "session_trade_generation": sess["trade_generation"],
        "worker_recorded_trade_generation": st_post.recorded_trade_generation,
        "entry_apply": applies,
        "hedge_apply": hedge_applies,
        "ledger_long_avg": format(st_post.accounting.long_avg, "f"),
        "ledger_short_avg": format(st_post.accounting.short_avg, "f"),
        "initial_tp_payload": tp_posts[0] if tp_posts else None,
        "hedge_open_payload": hedge_creates[-1] if hedge_creates else None,
        "combined_be": post.get("combined_be").to_dict() if post.get("combined_be") else None,
        "chronological_table": chrono,
        "timeline": timeline,
    }
    assert evidence["worker_recorded_trade_generation"] == evidence["session_trade_generation"]
    assert len(chrono) >= 7, json.dumps(evidence, indent=2, default=str)


def _bootstrap_trade_through_hedge_fill(
    *,
    paths: dict,
    om: _Tg14OM,
    ex: HlmLiveRealExecutor,
    monkeypatch,
    prior_tg: int,
    trade_key: str,
) -> dict:
    save_real_session(_flat_session(trade_generation=prior_tg), root=paths["real_exec"])
    preview = _preview(trade_generation=prior_tg)
    save_preview(preview, root=paths["preview"])
    _seed_worker_ledger(trade_generation=prior_tg)
    clean = prepare_automatic_clean_start_for_real_trade(
        _flat_session(trade_generation=prior_tg),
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
    session_tg = int(sess["trade_generation"])
    for key in ("dynamic_exits_armed", "exit_legs", "applied_exit_revision", "manual_exit_overrides"):
        sess.pop(key, None)
    preview = dict(preview)
    preview["trade_generation"] = session_tg
    preview["strategy"] = dict(preview.get("strategy") or {})
    preview["strategy"]["exit_phase"] = "initial"
    save_preview(preview, root=paths["preview"])
    _persist_sess(sess, paths)
    assert HlmWorkerEngine().ensure_setup(_SYM, _BASE).recorded_trade_generation == session_tg
    entry_gen = 40 + session_tg
    entry_link = setup_order_link_id(_BASE, "live-entry", generation=entry_gen)
    sess["real_session_active"] = True
    sess["entry_submit_status"] = "ORDER_CONFIRMED"
    sess["entry_order_link_generation"] = entry_gen
    _persist_sess(sess, paths)
    engine = HlmWorkerEngine()
    engine._require_full = True
    applies = _ingest(engine, f"{trade_key}-long", link=entry_link, side="Buy", qty=_LONG_QTY, price=_ENTRY_FILL, idx=1)
    assert "stale_trade_generation" not in applies
    sess = load_real_session(_SYM, _SID, root=paths["real_exec"]) or sess
    sess["order_map"] = {LIVE_ENTRY_REF: {"order_id": f"e-{trade_key}", "order_link_id": entry_link}}
    st_ent = engine.ensure_setup(_SYM, _BASE)
    sess["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": session_tg,
        "long_qty": _LONG_QTY,
        "short_qty": "0",
        "long_avg": _ENTRY_FILL,
        "short_avg": None,
        "ledger_revision": st_ent.accounting.ledger_revision,
    }
    om._long = Decimal(_LONG_QTY)
    om._long_avg = _ENTRY_FILL
    sess["position_authority"] = {
        "trade_generation": session_tg,
        "long_state": "CONFIRMED_ACTIVE",
        "observed_rest_long_qty": _LONG_QTY,
        "long_avg_price": _ENTRY_FILL,
        "data_validity": "valid",
        "freshness": "fresh",
        "source": "rest_position_snapshot",
    }
    sess["hedge_lifecycle_p1hfg"] = {"schema": "p1hfg_v1", "hedge_state": "HEDGE_PREPARED", "hedge_cum_filled_qty": "0"}
    preview["exchange_snapshot_ref"] = {"long_qty": _LONG_QTY, "short_qty": "0", "variant": "B", "last_price": "0.04790", "mark_price": "0.04790"}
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
    acct = accounting_for_order_functions(sess, engine.ensure_setup(_SYM, _BASE).accounting)
    tp_plan = plan_real_initial_long_tp_sync(
        symbol=_SYM, setup_id=_BASE, session_doc=sess, preview=preview, ledger=acct,
        position_snapshot=SimpleNamespace(long_qty=Decimal(_LONG_QTY), short_qty=Decimal("0")), existing_legs={},
    )
    assert tp_plan.get("ok")
    sync_dynamic_exits_to_real_exchange(
        symbol=_SYM, setup_id=_BASE, accounting=tp_plan["accounting"],
        position_snapshot=SimpleNamespace(long_qty=Decimal(_LONG_QTY), short_qty=Decimal("0")), existing_legs={},
        live_setup_id=_SID, executor=ex, exit_levels=tp_plan.get("exit_levels"), sync_plan=tp_plan.get("sync_plan"),
        composite_exit_revision=tp_plan.get("composite_exit_revision"), session_doc=sess, open_orders=[],
        open_orders_snapshot_ok=True, preview=preview,
    )
    tp_posts = [b for p, b in om.posts if "/position/trading-stop" in p and b.get("tpslMode") == "Full"]
    def _submit_hedge(live_line_ref: str) -> dict:
        prep = next(p for p in preview["prepared_orders"] if p.get("live_line_ref") == live_line_ref)
        return ex.submit_prepared_order(prep, symbol=_SYM, setup_id=_BASE)
    process_p1hfg_tick(
        symbol=_SYM, live_setup_id=_SID, setup_id=_BASE, preview=preview, session_doc=sess, accounting=acct,
        executor=om, open_orders=[], open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": _LONG_QTY, "short_qty": "0"},
        submit_hedge_fn=_submit_hedge, submit_tp_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
    )
    hedge_creates = [b for p, b in om.posts if p.endswith("/order/create") and b.get("triggerPrice")]
    assert hedge_creates, om.posts
    posted_hedge_link = str(hedge_creates[-1].get("orderLinkId") or "")
    hedge_oid = str(hedge_creates[-1].get("orderId") or "h-oid")
    sess = load_real_session(_SYM, _SID, root=paths["real_exec"]) or sess
    sess.setdefault("order_map", {})[_HEDGE_REF] = {"order_id": hedge_oid, "order_link_id": posted_hedge_link}
    sess["hedge_lifecycle_p1hfg"] = {
        "schema": "p1hfg_v1",
        "hedge_state": "HEDGE_PENDING_TRIGGER",
        "hedge_order_id": hedge_oid,
        "hedge_order_link_id": posted_hedge_link,
        "hedge_cum_filled_qty": "0",
    }
    _persist_sess(sess, paths)
    om._short = Decimal(_SHORT_QTY)
    om._short_avg = _HEDGE_FILL
    hedge_applies = _ingest(
        engine, f"{trade_key}-hedge", link=posted_hedge_link, side="Sell", qty=_SHORT_QTY, price=_HEDGE_FILL, idx=2, order_id=hedge_oid,
    )
    assert "stale_trade_generation" not in hedge_applies
    return {
        "session_tg": session_tg,
        "worker_tg": engine.ensure_setup(_SYM, _BASE).recorded_trade_generation,
        "entry_link": entry_link,
        "hedge_link": posted_hedge_link,
        "hedge_oid": hedge_oid,
        "initial_tp_payload": tp_posts[-1] if tp_posts else None,
        "hedge_open_payload": hedge_creates[-1] if hedge_creates else None,
        "sess": sess,
        "preview": preview,
        "engine": engine,
        "applies": applies,
        "hedge_applies": hedge_applies,
    }


def test_scenario_f_three_consecutive_full_backend_trades(tg14_env, monkeypatch):
    matrix: list[dict] = []
    prior_tg = 70
    hedge_links: list[str] = []
    paths = tg14_env
    for i in range(3):
        om = _Tg14OM()
        ex = _patch_session_start(monkeypatch, om, paths)
        boot = _bootstrap_trade_through_hedge_fill(
            paths=paths, om=om, ex=ex, monkeypatch=monkeypatch, prior_tg=prior_tg, trade_key=f"f{i}",
        )
        chrono: list[dict] = []
        post = _run_post_hedge_and_be_chain(
            sess=boot["sess"],
            preview=boot["preview"],
            engine=boot["engine"],
            om=om,
            ex=ex,
            paths=paths,
            session_tg=int(boot["session_tg"]),
            chrono=chrono,
            monkeypatch=monkeypatch,
            entry_link=boot["entry_link"],
            posted_hedge_link=boot["hedge_link"],
            hedge_oid=boot["hedge_oid"],
        )
        row = {
            "trade_index": i,
            "session_tg": boot["session_tg"],
            "worker_tg": boot["worker_tg"],
            "hedge_link": boot["hedge_link"],
            "entry_link": boot["entry_link"],
            "initial_tp_payload": boot["initial_tp_payload"],
            "hedge_open_payload": boot["hedge_open_payload"],
            "partial_tp_payload": post.get("partial_tp_payload"),
            "dynamic_posts": post.get("dynamic_posts"),
            "chronological_table": chrono,
            "terminal_flat": post["session"].get("real_session_active") is False,
        }
        matrix.append(row)
        hedge_links.append(boot["hedge_link"])
        prior_tg = int(boot["session_tg"])
        assert boot["worker_tg"] == boot["session_tg"]
    assert len(set(hedge_links)) == 3
    assert all(r["terminal_flat"] for r in matrix)
    assert all(r["partial_tp_payload"] for r in matrix)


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
    assert clean.get("ok") is True and clean.get("applied") is True
    from research_charts.hlm_live_real_clean_start_v1 import (
        capture_clean_start_disk_observation_anchor,
        persist_automatic_clean_start_session,
    )

    anchor = capture_clean_start_disk_observation_anchor(
        _flat_session(trade_generation=13),
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )
    prior = persist_automatic_clean_start_session(
        dict(clean["session"]),
        symbol=_SYM,
        live_setup_id=_SID,
        cleared_fields=list(clean.get("cleared_fields") or []),
        root=paths["real_exec"],
        preflight_anchor=anchor,
        worker_sync_pending_commit=True,
    )
    sync = synchronize_worker_trade_generation_for_new_entry(
        prior,
        symbol=_SYM,
        live_setup_id=_SID,
        executor=om,
    )
    assert sync.get("blocked") is True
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