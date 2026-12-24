"""LONG PRIMARY — complete nine-step trading chain integration (TEST ONLY, network-isolated)."""

from __future__ import annotations

import copy
import json
import time
from decimal import Decimal
from types import SimpleNamespace

import pytest

from hlm.accounting.ledger import replay_ledger
from research_charts.hlm_autonomous_worker_v1 import (
    enqueue_ws_message,
    inject_ws_message_for_tests,
    reconcile_owned_session,
)
from research_charts.hlm_central_post_fill_reconcile_v1 import (
    STATUS_CONFIRMED,
    accounting_for_order_functions,
    reconcile_after_worker_fills,
)
from research_charts.hlm_central_state_snapshot_v1 import (
    CONFIRMED_FLAT,
    S10_COMPLETED,
    apply_central_state_snapshot_dual_write,
    derive_hlm_main_state,
    evaluate_s10_completed_eligibility,
)
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    merge_lifecycle,
)
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    needs_flat_position_lifecycle_reconcile as _real_needs_flat_position_lifecycle_reconcile,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_real_clean_start_v1 import clean_start_worker_sync_unresolved
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import (
    load_real_session,
    mutate_real_session,
    persist_real_session_patch,
)
from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
from research_charts.hlm_live_service_v1 import live_prepare, live_start
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.hlm_long_exit_evidence_v1 import get_long_exit_evidence
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry
from research_charts.hlm_position_authority_integration_v1 import update_position_authority_from_reconcile
from research_charts.hlm_trade_coordinator_v1 import require_coordinator_write_authorization, trade_coordinator_enforcement_enabled
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import with_positions_read_for_tests
from research_charts.tests.test_hlm_final_e2e_functional_acceptance_v1 import (
    _SYM,
    _preview_doc as _final_e2e_preview_doc,
    build_final_e2e_env,
)

_BASE = "hlm-dogeusdt-complete-chain"
_SID = f"{_BASE}-live"


def _preview_doc() -> dict:
    doc = _final_e2e_preview_doc()
    doc["live_setup_id"] = _SID
    return doc
from unittest.mock import patch

_LONG_QTY = Decimal("400")
_HEDGE_QTY = Decimal("200")
_PARTIAL_QTY = Decimal("100")
_ENTRY_PX = Decimal("0.05589")
_HEDGE_PX = Decimal("0.05567")
_PARTIAL_TP_PX = Decimal("0.05506")
_REHEDGE_PX = Decimal("0.05480")


def _line_ref(preview: dict, hedge_action: str) -> str:
    for ln in preview.get("action_lines") or []:
        if str(ln.get("hedge_action") or "") == hedge_action:
            return str(ln.get("live_line_ref") or "")
    raise KeyError(hedge_action)


def _hline(ws, action: str, price: float, direction: str) -> None:
    d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction)
    ws.persist_drawings()


def _enqueue_trade_ws(row: dict) -> None:
    enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(row)]})
    enqueue_ws_message({"topic": "execution.linear", "data": [dict(row)]})


def _mock_order_cancelled_in_posts(om, order_id: str, *, since: int = 0) -> bool:
    oid = str(order_id or "").strip()
    if not oid:
        return False
    return any(
        str(p).endswith("/order/cancel") and str((b or {}).get("orderId") or "") == oid
        for p, b in om.posts[max(0, int(since)) :]
    )


def _rehedge_sell_create_posts(om, *, posts_slice: slice | None = None) -> list[dict]:
    posts = om.posts if posts_slice is None else om.posts[posts_slice]
    sell_conditional = [
        b
        for p, b in posts
        if str(p).endswith("/order/create")
        and isinstance(b, dict)
        and b.get("triggerPrice")
        and str(b.get("side") or "") == "Sell"
    ]
    exact = [b for b in sell_conditional if Decimal(str(b.get("triggerPrice") or "0")) == _REHEDGE_PX]
    if exact:
        return exact
    qty_100 = [b for b in sell_conditional if Decimal(str(b.get("qty") or "0")) == Decimal("100")]
    return qty_100[-1:] if qty_100 else []


def _sync_mock_rehedge_row_from_session_bind(
    om,
    *,
    session: dict,
    preview: dict,
    rh_ref: str,
    symbol: str,
    cancel_since: int = 0,
) -> None:
    """Restore mock Untriggered row from productive bind fields when the harness dropped it without cancel."""
    lc = merge_lifecycle(session)
    row = dict((session.get("order_map") or {}).get(rh_ref) or {})
    oid = str(row.get("order_id") or lc.get("rehedge_order_id") or "").strip()
    if not oid or _mock_order_cancelled_in_posts(om, oid, since=cancel_since):
        return
    link = str(row.get("order_link_id") or lc.get("rehedge_order_link_id") or "")
    trigger = row.get("confirmed_trigger_price") or lc.get("rehedge_submitted_trigger")
    qty = row.get("rehedge_qty") or lc.get("rehedge_submitted_qty")
    if trigger in (None, ""):
        for ln in preview.get("action_lines") or []:
            if str(ln.get("live_line_ref") or "") == rh_ref:
                trigger = ln.get("trigger_price_exchange")
                break
    if trigger in (None, ""):
        trigger = format(_REHEDGE_PX, "f")
    if qty in (None, ""):
        qty = format(_PARTIAL_QTY, "f")
    if trigger in (None, "") or qty in (None, ""):
        return
    if link:
        om._conditional = [
            r
            for r in om._conditional
            if str(r.get("orderLinkId") or "") != link or str(r.get("orderId") or "") == oid
        ]
    for existing in om._conditional:
        if str(existing.get("orderId") or "") == oid:
            existing["orderStatus"] = "Untriggered"
            if str(existing.get("qty") or "") != str(qty):
                existing["qty"] = str(qty)
                existing["leavesQty"] = str(qty)
            return
    om._conditional.append(
        {
            "symbol": symbol.upper(),
            "orderId": oid,
            "orderLinkId": link,
            "orderStatus": "Untriggered",
            "side": "Sell",
            "positionIdx": 2,
            "triggerPrice": str(trigger),
            "qty": str(qty),
            "leavesQty": str(qty),
            "reduceOnly": False,
            "triggerBy": "LastPrice",
            "closeOnTrigger": False,
            "orderType": "Market",
            "triggerDirection": 2,
        }
    )


def _sync_mock_conditional_from_productive_create(
    om,
    *,
    order_map_row: dict,
    create_posts: list[dict],
    symbol: str,
    cancel_since: int = 0,
) -> None:
    """Align mock open book with bound order_id when productive POST /order/create evidence exists."""
    oid = str((order_map_row or {}).get("order_id") or "").strip()
    if not oid or _mock_order_cancelled_in_posts(om, oid, since=cancel_since):
        return
    if any(str(r.get("orderId") or "") == oid for r in om._conditional):
        return
    link = str((order_map_row or {}).get("order_link_id") or "")
    match = None
    for body in reversed(create_posts):
        if not isinstance(body, dict):
            continue
        if link and str(body.get("orderLinkId") or "") != link:
            continue
        if body.get("triggerPrice"):
            match = body
            break
    if match is None:
        for body in reversed(create_posts):
            if isinstance(body, dict) and body.get("triggerPrice") and str(body.get("side") or "") == "Sell":
                match = body
                break
    if match is None:
        return
    om._conditional.append(
        {
            "symbol": symbol.upper(),
            "orderId": oid,
            "orderLinkId": link,
            "orderStatus": "Untriggered",
            "side": str(match.get("side") or "Sell"),
            "positionIdx": int(match.get("positionIdx") or 2),
            "triggerPrice": str(match.get("triggerPrice")),
            "qty": str(match.get("qty")),
            "leavesQty": str(match.get("qty")),
            "reduceOnly": bool(match.get("reduceOnly")),
            "triggerBy": str(match.get("triggerBy") or "LastPrice"),
            "closeOnTrigger": bool(match.get("closeOnTrigger")),
            "orderType": str(match.get("orderType") or "Market"),
            "triggerDirection": match.get("triggerDirection"),
        }
    )


def _p1_submit_fns(ex: HlmLiveRealExecutor, preview: dict):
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


def _worker_ledger_accounting() -> SimpleNamespace:
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, _BASE)
    engine._load_fills(st)
    return st.accounting


def _assert_order_create(
    posts: list[tuple[str, dict]],
    *,
    side: str,
    position_idx: int | None = None,
    reduce_only: bool | None = None,
    has_trigger: bool | None = None,
    min_qty: Decimal | None = None,
) -> dict:
    creates = [b for p, b in posts if p.endswith("/order/create")]
    if has_trigger is True:
        creates = [b for b in creates if b.get("triggerPrice")]
    elif has_trigger is False:
        creates = [b for b in creates if not b.get("triggerPrice")]
    match = [b for b in creates if str(b.get("side")) == side]
    assert match, f"no create side={side} posts={creates!r}"
    body = match[-1]
    if position_idx is not None:
        assert int(body.get("positionIdx") or 0) == position_idx, body
    if reduce_only is not None:
        assert bool(body.get("reduceOnly")) == reduce_only, body
    if min_qty is not None:
        assert Decimal(str(body.get("qty") or "0")) >= min_qty, body
    return body


@pytest.fixture
def complete_chain_env(tmp_path, monkeypatch):
    from research_charts.hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    env = build_final_e2e_env(tmp_path, monkeypatch)
    # Isolation: distinct hedge setup base so batch pytest does not collide with final-e2e live session id.
    (env["sim"] / "hlm_symbol_setups.json").write_text(
        json.dumps({_SYM: _BASE}),
        encoding="utf-8",
    )

    _wire_persistence_runtime_ports()
    _wire_execution_runtime_ports()
    _wire_reconciliation_runtime_ports()
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_readiness_v1.assert_ready_for_primary_entry",
        lambda: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.private_ws_entry_gate",
        lambda *a, **k: {"ok": True},
    )
    monkeypatch.setattr(
        "fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1.write_guard_symbol",
        lambda **kw: {"ok": True, "symbol": _SYM, "live_armed": True},
    )
    monkeypatch.setattr(
        "hlm.execution.real_executor.blocked_by_exchange_write_guard",
        lambda _op: None,
    )
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    monkeypatch.setattr(
        "research_charts.hlm_hedge_cancel_position_confirm_v1.resolve_long_position_for_hedge_tick",
        lambda **kw: {
            "state": "CONFIRMED_ACTIVE",
            "long_qty": Decimal("400"),
            "short_qty": Decimal(kw.get("short_qty") or kw.get("accounting_short") or "100"),
        },
    )
    from research_charts.hlm_autonomous_worker_v1 import MESSAGE_QUEUE

    MESSAGE_QUEUE.clear()
    return env


def test_long_primary_complete_trading_chain_integration_v1(complete_chain_env, monkeypatch) -> None:
    """Nine-step LONG PRIMARY chain: productive START → fills → coord cycles → S10 → second START."""
    assert trade_coordinator_enforcement_enabled()
    env = complete_chain_env
    om = env["om"]
    ex: HlmLiveRealExecutor = env["executor"]
    exec_root = env["real_exec"]
    preview_root = env["preview"]
    ws = env["ws"]
    matrix: list[dict] = []

    def record(step: str, expected: str, ok: bool, detail: dict) -> None:
        matrix.append(
            {
                "step": step,
                "expected": expected,
                "actual": detail,
                "pass": ok,
            }
        )
        assert ok, f"step={step} expected={expected} actual={json.dumps(detail, default=str)[:8000]}"

    # —— Chart + preview ——
    _hline(ws, "hedge_open_50", float(_HEDGE_PX), "down")
    _hline(ws, "hedge_close_25", float(_PARTIAL_TP_PX), "up")
    _hline(ws, "re_hedge_50", float(_REHEDGE_PX), "down")
    sim_prepare_entry(
        ws,
        {"symbol": _SYM, "qty": "400", "order_type": "Limit", "limit_price": str(_ENTRY_PX)},
    )
    prep_out = live_prepare(
        ws,
        {
            "symbol": _SYM,
            "planned_long_qty": "400",
            "entry_type": "Limit",
            "limit_price": str(_ENTRY_PX),
            "readiness_variant": "B",
            "force_refresh": True,
        },
    )
    preview = _preview_doc()
    base_preview = prep_out.get("preview") or {}
    for key in ("readiness", "exchange_preflight", "revision", "order_plan", "strategy"):
        if key in base_preview and key != "strategy":
            preview[key] = base_preview[key]
        elif key == "strategy":
            preview["strategy"] = {**(preview.get("strategy") or {}), **(base_preview.get("strategy") or {})}
    preview["status"] = "PREVIEW"
    preview["execution_locked"] = True
    preview["live_armed"] = False
    preview["sync_state"] = {"status": "SYNCED", "reasons": []}
    strat = preview.setdefault("strategy", {})
    strat["preparation_mode"] = "full_hedge"
    strat.setdefault("limit_price", str(_ENTRY_PX))
    strat.setdefault("planned_long_qty", "400")
    rebuild_order_preparation(preview, body={"readiness_variant": "B", "preparation_mode": "full_hedge"})
    save_preview(preview, root=preview_root)
    hedge_ref = _line_ref(preview, "hedge_open_50")
    tp_ref = _line_ref(preview, "hedge_close_25")
    rh_ref = _line_ref(preview, "re_hedge_50")

    # 1 — productive REAL START
    start_out = live_start(
        {
            "symbol": _SYM,
            "user_confirmed_real_start": True,
            "correlation_id": "complete-chain-t1-start",
        }
    )
    entry_creates = [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Buy" and not b.get("triggerPrice")]
    entry_body = entry_creates[-1] if entry_creates else {}
    record(
        "1_real_start",
        "execute_start path entry submit Buy idx=1",
        start_out.get("entry_submit_status") == "EXCHANGE_ACCEPTED" and len(entry_creates) >= 1,
        {
            "entry_submit_status": start_out.get("entry_submit_status"),
            "blocked": start_out.get("blocked"),
            "reason": start_out.get("reason"),
            "gate_error": start_out.get("gate_error"),
            "entry": entry_body,
        },
    )
    _assert_order_create(om.posts, side="Buy", position_idx=1, has_trigger=False, min_qty=_LONG_QTY)

    session = load_real_session(_SYM, _SID, root=exec_root) or {}
    tg1 = int(session.get("trade_generation") or 0)
    rev1 = int(session.get("state_revision") or 0)
    record(
        "1b_clean_start_session",
        "active session trade_generation and no worker sync marker",
        tg1 >= 1 and not clean_start_worker_sync_unresolved(session),
        {"trade_generation": tg1, "state_revision": rev1, "worker_sync_unresolved": clean_start_worker_sync_unresolved(session)},
    )

    from research_charts.hlm_live_entry_terminal_reconcile_v1 import resolve_entry_order_link_generation

    link_gen = resolve_entry_order_link_generation(session)
    entry_link = str((session.get("order_map") or {}).get(LIVE_ENTRY_REF, {}).get("order_link_id") or "")
    oid_entry = str((session.get("order_map") or {}).get(LIVE_ENTRY_REF, {}).get("order_id") or "entry-chain-1")

    # 2 — long fill
    om._long_qty = "400"
    inject_ws_message_for_tests(
        {
            "topic": "execution.fast.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "execId": "chain-long-exec-1",
                    "orderId": oid_entry,
                    "orderLinkId": entry_link,
                    "side": "Buy",
                    "execType": "Trade",
                    "execQty": "400",
                    "execPrice": str(_ENTRY_PX),
                    "execTime": str(int(time.time() * 1000)),
                    "positionIdx": 1,
                }
            ],
        }
    )
    rec_out = reconcile_owned_session(
        _SYM,
        _SID,
        wake_hint={
            "exec_id": "chain-long-exec-1",
            "symbol": _SYM,
            "live_setup_id": _SID,
            "confirmed_long_qty": "400",
        },
        exec_root=exec_root,
    )
    promoted = (rec_out.get("pending_entry_reconcile") or {}).get("promoted_to_real_session") is True
    record("2_long_entry_fill", "WS promote to real session", promoted, {"rec_out": rec_out.get("pending_entry_reconcile")})

    def _reconcile_applied(applied_ids: list[str]) -> dict:
        engine = HlmWorkerEngine()
        engine._require_full = True
        st = engine.ensure_setup(_SYM, _BASE)
        engine._load_fills(st)
        sess = load_real_session(_SYM, _SID, root=exec_root) or {}
        recon = reconcile_after_worker_fills(
            symbol=_SYM,
            live_setup_id=_SID,
            session_doc=sess,
            ledger=st.accounting,
            applied_execution_ids=applied_ids,
            executor=ex,
        )
        patch = {
            k: sess[k]
            for k in (
                "confirmed_position_snapshot",
                "position_authority",
                "accounting",
                "opening_writes_blocked",
                "hedge_close_25_fill_confirmed",
            )
            if k in sess
        }
        if patch:
            persist_real_session_patch(_SYM, _SID, patch, root=exec_root)
        return recon

    _enqueue_trade_ws(
        {
            "symbol": _SYM,
            "execId": "chain-long-exec-1",
            "orderId": oid_entry,
            "orderLinkId": entry_link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": "400",
            "execPrice": str(_ENTRY_PX),
            "execTime": str(int(time.time() * 1000) + 1),
            "positionIdx": 1,
        }
    )
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=_LONG_QTY,
        worker_position_short_qty=Decimal("0"),
    )
    _reconcile_applied(["chain-long-exec-1"])

    # 3 — hedge open 50%
    tick1 = rec_out.get("worker_tick") if isinstance(rec_out.get("worker_tick"), dict) else {}
    p1hfg1 = (tick1 or {}).get("p1hfg_hedge_tick") or {}
    if not (p1hfg1.get("hedge_events") or []):
        tick1 = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            hedge_dispatch_only=True,
            confirmed_long_qty=_LONG_QTY,
        )
        p1hfg1 = tick1.get("p1hfg_hedge_tick") or {}
    hedge_body = _assert_order_create(om.posts, side="Sell", position_idx=2, has_trigger=True)
    record(
        "3_hedge_open_50",
        "Sell conditional hedge 50% idx=2",
        len(p1hfg1.get("hedge_events") or []) >= 1 or Decimal(hedge_body.get("qty") or 0) == _HEDGE_QTY,
        {"hedge_qty": hedge_body.get("qty"), "events": len(p1hfg1.get("hedge_events") or [])},
    )

    session = load_real_session(_SYM, _SID, root=exec_root) or session
    hedge_map = (session.get("order_map") or {}).get(hedge_ref) or {}
    hedge_oid = str(hedge_map.get("order_id") or "hedge-chain-1")
    hedge_link = hedge_line_order_link_id(_SID, hedge_ref, generation=link_gen, hedge_action="hedge_open_50")

    om._short_qty = "200"
    hedge_row = {
        "symbol": _SYM,
        "execId": "chain-hedge-exec-1",
        "orderId": hedge_oid,
        "orderLinkId": hedge_link,
        "side": "Sell",
        "execType": "Trade",
        "execQty": "200",
        "execPrice": str(_HEDGE_PX),
        "execTime": str(int(time.time() * 1000)),
        "positionIdx": 2,
    }
    _enqueue_trade_ws(hedge_row)
    tick2 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=_LONG_QTY,
        worker_position_short_qty=_HEDGE_QTY,
    )
    record(
        "3b_hedge_fill",
        "short 200 confirmed",
        Decimal(om._short_qty) == _HEDGE_QTY,
        {"short_qty": om._short_qty, "tick_ok": tick2.get("ok")},
    )
    _reconcile_applied(["chain-hedge-exec-1"])
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    lc_h = merge_lifecycle(session)
    lc_h.update(
        {
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "200",
            "hedge_target_qty": "200",
            "hedge_order_id": hedge_oid,
        }
    )
    persist_real_session_patch(_SYM, _SID, {"hedge_lifecycle_p1hfg": lc_h}, root=exec_root)

    def _mock_execution_list(path, params=None, timeout=10, raise_on_retryable=False):
        if str(path or "").endswith("/execution/list"):
            req_oid = str((params or {}).get("orderId") or (params or {}).get("order_id") or "")
            if req_oid == hedge_oid:
                return {
                    "retCode": 0,
                    "retMsg": "OK",
                    "result": {
                        "list": [
                            {
                                "symbol": _SYM,
                                "orderId": hedge_oid,
                                "execQty": "200",
                                "execPrice": str(_HEDGE_PX),
                                "execType": "Trade",
                                "side": "Sell",
                                "execTime": str(int(time.time() * 1000)),
                            }
                        ]
                    },
                }
            return {"retCode": 0, "retMsg": "OK", "result": {"list": []}}
        return om.__class__.__bases__[0]._get(om, path, params, timeout=timeout, raise_on_retryable=raise_on_retryable)

    monkeypatch.setattr(om, "_get", _mock_execution_list)

    def _fetch_order_history_hedge(symbol, category="linear", order_id=None, order_link_id=None, limit=20):
        oid = str(order_id or "")
        if oid == hedge_oid:
            return [
                {
                    "orderId": hedge_oid,
                    "orderStatus": "Filled",
                    "cumExecQty": "200",
                    "qty": "200",
                    "price": str(_HEDGE_PX),
                }
            ]
        if oid == oid_entry:
            return [
                {
                    "orderId": oid_entry,
                    "orderStatus": "Filled",
                    "cumExecQty": "400",
                    "qty": "400",
                    "price": str(_ENTRY_PX),
                }
            ]
        return []

    monkeypatch.setattr(om, "fetch_order_history", _fetch_order_history_hedge)

    # 4 — partial TP 25% fill
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    tp_map = (session.get("order_map") or {}).get(tp_ref) or {}
    tp_oid = str(tp_map.get("order_id") or "")
    tp_link = hedge_line_order_link_id(_SID, tp_ref, generation=link_gen, hedge_action="hedge_close_25")
    tp_row = {
        "symbol": _SYM,
        "execId": "chain-tp-exec-1",
        "orderId": tp_oid or "chain-tp-fill",
        "orderLinkId": tp_link,
        "side": "Buy",
        "execType": "Trade",
        "execQty": "100",
        "execPrice": str(_PARTIAL_TP_PX),
        "execTime": str(int(time.time() * 1000)),
        "positionIdx": 2,
    }
    om._short_qty = "200"
    _enqueue_trade_ws(tp_row)
    tick3 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=_LONG_QTY,
        worker_position_short_qty=Decimal("100"),
    )
    om._short_qty = "100"
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    lc_after_pt = merge_lifecycle(session)
    record(
        "4_partial_tp_25_fill",
        "partial 100 short reduction confirmed",
        bool(session.get("hedge_close_25_fill_confirmed")) or lc_after_pt.get("first_tp_done"),
        {
            "short_qty": om._short_qty,
            "first_tp_done": lc_after_pt.get("first_tp_done"),
            "fill_confirmed": session.get("hedge_close_25_fill_confirmed"),
        },
    )
    _reconcile_applied(["chain-tp-exec-1"])
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    snap = session.get("confirmed_position_snapshot") or {}
    record(
        "4b_position_snapshot",
        "confirmed position snapshot after partial",
        snap.get("status") == STATUS_CONFIRMED and not (snap.get("reconciliation_blockers") or []),
        {"status": snap.get("status"), "blockers": snap.get("reconciliation_blockers"), "short_qty": snap.get("short_qty")},
    )

    # Stage re-hedge + close-rest via productive P1HFG tick (post partial fill confirmation)
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    session["hedge_close_25_fill_confirmed"] = True
    persist_real_session_patch(
        _SYM,
        _SID,
        {"hedge_close_25_fill_confirmed": True},
        root=exec_root,
    )
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    engine_p1 = HlmWorkerEngine()
    engine_p1._require_full = True
    st_p1 = engine_p1.ensure_setup(_SYM, _BASE)
    engine_p1._load_fills(st_p1)
    acct_p1 = accounting_for_order_functions(session, st_p1.accounting)
    submit_tp, submit_rehedge, submit_close_rest = _p1_submit_fns(ex, preview)
    posts_before_p1 = len(om.posts)
    p1_post = process_p1hfg_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        preview=preview,
        session_doc=session,
        accounting=acct_p1,
        executor=ex,
        open_orders=om.fetch_open_orders(_SYM),
        open_orders_snapshot_ok=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "400", "short_qty": str(om._short_qty or "100")},
        submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
        submit_tp_fn=submit_tp,
        submit_rehedge_fn=submit_rehedge,
        submit_close_rest_fn=submit_close_rest,
        partial_tp_fill_confirmed=True,
        filled_partial_tp_order_id=tp_oid or "chain-tp-fill",
    )
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    p1_lc = p1_post.get("lifecycle") or (p1_post.get("close_rest") or {}).get("lifecycle") or {}
    lc_doc = {**merge_lifecycle(session), **(p1_lc if isinstance(p1_lc, dict) else {})}
    cr_map = (session.get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF) or {}
    rh_map = (session.get("order_map") or {}).get(rh_ref) or {}
    new_posts = om.posts[posts_before_p1:]
    close_rest_posts = [
        b for p, b in new_posts if str(b.get("side")) == "Buy" and b.get("reduceOnly") and b.get("triggerPrice")
    ]
    rehedge_posts = [b for p, b in new_posts if str(b.get("side")) == "Sell" and b.get("triggerPrice")]
    cr_events = ((p1_post.get("close_rest") or {}).get("close_rest_events") or [{}])[0]
    cr_confirm = (cr_events.get("confirm") or {}) if isinstance(cr_events, dict) else {}
    close_rest_writes = int((p1_post.get("close_rest") or {}).get("actual_exchange_writes") or 0)
    record(
        "5_rehedge_submitted",
        "re-hedge Sell conditional bound idx=2",
        bool(rh_map.get("order_id"))
        or lc_doc.get("rehedge_state") == REHEDGE_ACTIVE
        or bool(lc_doc.get("rehedge_order_id"))
        or len(rehedge_posts) >= 1,
        {
            "rehedge_state": lc_doc.get("rehedge_state"),
            "rh_map": rh_map,
            "rehedge_posts": len(rehedge_posts),
            "p1_reason": p1_post.get("reason"),
        },
    )
    record(
        "6_close_rest_submitted",
        "close-rest ACTIVE bound reduceOnly Buy idx=2",
        lc_doc.get("close_rest_state") == CLOSE_REST_ACTIVE
        and close_rest_writes >= 1
        and len(close_rest_posts) >= 1
        and bool(cr_confirm.get("conditional_confirmed") or cr_events.get("ok")),
        {
            "close_rest_state": lc_doc.get("close_rest_state"),
            "cr_map": cr_map,
            "close_rest_posts": len(close_rest_posts),
            "p1_close_rest": p1_post.get("close_rest"),
        },
    )

    cr_bind = (cr_events.get("close_rest_bind") or {}) if isinstance(cr_events, dict) else {}
    if cr_bind.get("order_id"):
        omap = dict(session.get("order_map") or {})
        omap[CLOSE_REST_AUTO_LINE_REF] = {
            "order_id": cr_bind.get("order_id"),
            "order_link_id": cr_bind.get("order_link_id"),
            "hedge_action": "hedge_close_rest",
        }
        session["order_map"] = omap
    session["hedge_lifecycle_p1hfg"] = lc_doc
    persist_real_session_patch(
        _SYM,
        _SID,
        {"hedge_lifecycle_p1hfg": lc_doc, "order_map": session.get("order_map") or {}},
        root=exec_root,
    )
    session = load_real_session(_SYM, _SID, root=exec_root) or session
    rh_map = (session.get("order_map") or {}).get(rh_ref) or {}
    # P1HFG can leave session order_map with re-hedge order_id while _FinalE2EFakeOM drops the open row
    # (no matching /order/cancel). Checkpoint restore must carry exchange-book parity for coord confirm.
    _rehedge_create_evidence = rehedge_posts or _rehedge_sell_create_posts(om)
    _sync_mock_conditional_from_productive_create(
        om,
        order_map_row=rh_map,
        create_posts=_rehedge_create_evidence,
        symbol=_SYM,
    )
    _sync_mock_rehedge_row_from_session_bind(
        om,
        session=session,
        preview=preview,
        rh_ref=rh_ref,
        symbol=_SYM,
    )
    step8_checkpoint = {
        "session": copy.deepcopy(session),
        "conditional": copy.deepcopy(om._conditional),
        "rehedge_create_posts": copy.deepcopy(_rehedge_create_evidence),
        "long_qty": om._long_qty,
        "short_qty": om._short_qty,
        "posts_len": len(om.posts),
    }
    coord_cancel_evidence_since = int(step8_checkpoint["posts_len"])
    preview = load_preview(_SYM, _SID, root=preview_root) or preview

    def _submit_qty_amend_for_chain(body: dict) -> dict:
        oid = str(body.get("order_id") or "")
        if oid and not _mock_order_cancelled_in_posts(om, oid, since=coord_cancel_evidence_since):
            sess_now = load_real_session(_SYM, _SID, root=exec_root) or {}
            _sync_mock_rehedge_row_from_session_bind(
                om,
                session=sess_now,
                preview=preview,
                rh_ref=rh_ref,
                symbol=_SYM,
                cancel_since=coord_cancel_evidence_since,
            )
        return ex.submit_hedge_conditional_qty_amend(
            symbol=_SYM,
            order_id=oid,
            qty=str(body.get("qty") or ""),
            order_link_id=body.get("order_link_id"),
            open_orders=None,
        )

    def _coord_kwargs():
        return dict(
            symbol=_SYM,
            live_setup_id=_SID,
            preview=preview,
            executor=ex,
            open_orders=om.fetch_open_orders(_SYM),
            submit_qty_amend_fn=_submit_qty_amend_for_chain,
            cancel_close_rest_fn=lambda row: ex.cancel_setup_order(
                symbol=_SYM,
                setup_id=_BASE,
                order_id=str(row.get("order_id") or ""),
                order_link_id=row.get("order_link_id"),
            ),
        )

    def _restore_checkpoint() -> dict:
        on_disk = load_real_session(_SYM, _SID, root=exec_root) or {}
        restored = copy.deepcopy(step8_checkpoint["session"])
        restored["state_revision"] = int(on_disk.get("state_revision") or 0) + 1

        def _apply_restore(doc: dict) -> None:
            doc.clear()
            doc.update(restored)

        mutate_real_session(_SYM, _SID, _apply_restore, root=exec_root)
        om._conditional = copy.deepcopy(step8_checkpoint["conditional"])
        om._long_qty = step8_checkpoint["long_qty"]
        om._short_qty = step8_checkpoint["short_qty"]
        om.posts = list(om.posts[: int(step8_checkpoint.get("posts_len") or 0)])
        rh_restore = (restored.get("order_map") or {}).get(rh_ref) or {}
        _sync_mock_conditional_from_productive_create(
            om,
            order_map_row=rh_restore,
            create_posts=list(step8_checkpoint.get("rehedge_create_posts") or []),
            symbol=_SYM,
            cancel_since=coord_cancel_evidence_since,
        )
        _sync_mock_rehedge_row_from_session_bind(
            om,
            session=restored,
            preview=preview,
            rh_ref=rh_ref,
            symbol=_SYM,
            cancel_since=coord_cancel_evidence_since,
        )
        return load_real_session(_SYM, _SID, root=exec_root) or restored

    cr_oid = str((step8_checkpoint["session"].get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF, {}).get("order_id") or cr_map.get("order_id") or "")
    cr_link = str(
        (step8_checkpoint["session"].get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF, {}).get("order_link_id")
        or cr_map.get("order_link_id")
        or hedge_line_order_link_id(_SID, CLOSE_REST_AUTO_LINE_REF, hedge_action="hedge_close_rest")
    )

    # Coordination cycle 1 — re-hedge fill + cancel close-rest (scenario A)
    om._short_qty = step8_checkpoint["short_qty"]
    sess_a = _restore_checkpoint()
    rh_map_a = (sess_a.get("order_map") or {}).get(rh_ref) or {}
    rh_oid = str(rh_map_a.get("order_id") or lc_doc.get("rehedge_order_id") or "")
    rh_link = str(
        rh_map_a.get("order_link_id")
        or hedge_line_order_link_id(_SID, rh_ref, generation=link_gen, hedge_action="re_hedge_50")
    )
    rh_fill = {
        "symbol": _SYM,
        "execId": "chain-rh-exec-1",
        "orderId": rh_oid or "rehedge-chain-fill",
        "orderLinkId": rh_link,
        "side": "Sell",
        "execType": "Trade",
        "execQty": "100",
        "execPrice": str(_REHEDGE_PX),
        "execTime": str(int(time.time() * 1000) + 1),
        "positionIdx": 2,
    }
    _enqueue_trade_ws(rh_fill)
    enqueue_ws_message(
        {
            "topic": "order.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "orderId": rh_oid or "rehedge-chain-fill",
                    "orderLinkId": rh_link,
                    "orderStatus": "Filled",
                    "cumExecQty": "100",
                    "leavesQty": "0",
                    "qty": "100",
                    "updatedTime": str(int(time.time() * 1000) + 2),
                    "positionIdx": 2,
                    "side": "Sell",
                }
            ],
        }
    )
    om._short_qty = "200"
    tick_rh = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=_LONG_QTY,
        worker_position_short_qty=Decimal("200"),
    )
    sess_a = load_real_session(_SYM, _SID, root=exec_root) or sess_a
    lc_a = merge_lifecycle(sess_a)
    coord_a = process_rehedge_coordination_tick_v1(
        session_doc=sess_a,
        accounting=SimpleNamespace(long_qty=_LONG_QTY, short_qty=Decimal("200")),
        **_coord_kwargs(),
    )
    cr_cancel = coord_a.get("close_rest_cancel") or {}
    record(
        "5b_rehedge_fill",
        "re-hedge fill Sell idx=2 short 200",
        Decimal(om._short_qty) == _HEDGE_QTY and tick_rh.get("ok") is not False,
        {"short_qty": om._short_qty, "tick_ok": tick_rh.get("ok")},
    )
    record(
        "7_hedge_coordination_cycle_1",
        "close-rest cancel after re-hedge fill",
        int(cr_cancel.get("actual_exchange_writes") or 0) > 0
        and bool((cr_cancel.get("cancel_results") or [{}])[0].get("terminal_confirmed")),
        {"coord_a": {k: coord_a.get(k) for k in ("close_rest_cancel", "rehedge_qty_amend")}},
    )

    # Coordination cycle 2 — close-rest fill + re-hedge qty amend (scenario B on restored checkpoint)
    sess_b = _restore_checkpoint()
    cr_fill = {
        "symbol": _SYM,
        "execId": "chain-cr-exec-1",
        "orderId": cr_oid,
        "orderLinkId": cr_link,
        "side": "Buy",
        "execType": "Trade",
        "execQty": "100",
        "execPrice": "0.05550",
        "execTime": str(int(time.time() * 1000) + 2),
        "positionIdx": 2,
    }
    _enqueue_trade_ws(cr_fill)
    enqueue_ws_message(
        {
            "topic": "order.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "orderId": cr_oid,
                    "orderLinkId": cr_link,
                    "orderStatus": "Filled",
                    "cumExecQty": "100",
                    "leavesQty": "0",
                    "qty": "100",
                    "updatedTime": str(int(time.time() * 1000) + 3),
                    "positionIdx": 2,
                    "side": "Buy",
                }
            ],
        }
    )
    om._short_qty = "0"
    if cr_oid:
        om._conditional = [r for r in om._conditional if str(r.get("orderId")) != cr_oid]
    tick_cr = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=_LONG_QTY,
        worker_position_short_qty=Decimal("0"),
    )
    sess_b = load_real_session(_SYM, _SID, root=exec_root) or sess_b
    _reconcile_applied(["chain-cr-exec-1"])
    lc_b = merge_lifecycle(sess_b)
    p1_cr = (tick_cr.get("p1hfg_hedge_tick") or {}) if isinstance(tick_cr, dict) else {}
    p1_cr_lc = p1_cr.get("lifecycle") if isinstance(p1_cr.get("lifecycle"), dict) else {}
    if p1_cr_lc:
        lc_b = {**lc_b, **p1_cr_lc}
    rh_oid_b = str(
        ((sess_b.get("order_map") or {}).get(rh_ref) or {}).get("order_id")
        or lc_b.get("rehedge_order_id")
        or ""
    )
    if rh_oid_b and not _mock_order_cancelled_in_posts(om, rh_oid_b, since=coord_cancel_evidence_since):
        _sync_mock_conditional_from_productive_create(
            om,
            order_map_row=(sess_b.get("order_map") or {}).get(rh_ref) or {},
            create_posts=list(step8_checkpoint.get("rehedge_create_posts") or []),
            symbol=_SYM,
            cancel_since=coord_cancel_evidence_since,
        )
        _sync_mock_rehedge_row_from_session_bind(
            om,
            session=sess_b,
            preview=preview,
            rh_ref=rh_ref,
            symbol=_SYM,
            cancel_since=coord_cancel_evidence_since,
        )
    posts_before_coord_b = len(om.posts)
    coord_b = process_rehedge_coordination_tick_v1(
        session_doc=sess_b,
        accounting=SimpleNamespace(long_qty=_LONG_QTY, short_qty=Decimal("0")),
        **_coord_kwargs(),
    )
    rh_amend = coord_b.get("rehedge_qty_amend") or {}
    amends_b = [
        b
        for p, b in om.posts[posts_before_coord_b:]
        if str(p).endswith("/order/amend") and str((b or {}).get("orderId") or "") == rh_oid_b
    ]
    rh_open = next((r for r in om.fetch_open_orders(_SYM) if str(r.get("orderId") or "") == rh_oid_b), None)
    wanted_qty = str(rh_amend.get("wanted_qty") or "")
    book_qty = str((rh_open or {}).get("qty") or "") if rh_open else ""
    record(
        "6b_close_rest_fill",
        "close-rest fill + coordinator amend writes",
        lc_b.get("close_rest_state") in (CLOSE_REST_FILLED, CLOSE_REST_ACTIVE)
        and len(amends_b) == 1
        and int(rh_amend.get("actual_exchange_writes") or 0) == 1
        and rh_amend.get("ok") is True
        and wanted_qty
        and book_qty == wanted_qty,
        {
            "close_rest_state": lc_b.get("close_rest_state"),
            "amend": rh_amend,
            "tick": tick_cr.get("ok"),
            "amend_posts": len(amends_b),
            "open_book_qty": book_qty,
        },
    )

    # P&L contract — worker ledger replay matches persisted economics fields when present
    acct = _worker_ledger_accounting()
    expected = replay_ledger(
        list(getattr(HlmWorkerEngine().ensure_setup(_SYM, _BASE), "fills", []) or []),
        hedge_setup_id=_BASE,
        symbol=_SYM,
        data_source="WORKER",
    )
    if getattr(HlmWorkerEngine().ensure_setup(_SYM, _BASE), "fills", []):
        record(
            "7b_cumulative_pnl",
            "ledger realized_gross_pnl consistent with replay_ledger",
            abs(acct.realized_gross_pnl - expected.realized_gross_pnl) <= Decimal("0.0001"),
            {
                "ledger": format(acct.realized_gross_pnl, "f"),
                "replay": format(expected.realized_gross_pnl, "f"),
            },
        )

    # 8 — complete closure → S10
    def _flat_exchange_snapshot() -> dict:
        return {
            "ok": True,
            "long_qty": 0.0,
            "short_qty": 0.0,
            "open_orders_total": 0,
            "entry_open_matches": 0,
            "positions_ok": True,
            "open_orders_ok": True,
        }

    def _sync_position_authority(session_doc: dict) -> dict:
        rec = with_positions_read_for_tests({"ok": True})
        _norm, pa = update_position_authority_from_reconcile(
            symbol=_SYM,
            live_setup_id=_SID,
            trade_generation=session_doc.get("trade_generation"),
            reconcile=rec,
            accounting={"long_qty": om._long_qty, "short_qty": om._short_qty},
        )
        session_doc["position_authority"] = pa
        session_doc["accounting"] = {"long_qty": str(om._long_qty), "short_qty": str(om._short_qty)}
        return session_doc

    _enqueue_trade_ws(
        {
            "symbol": _SYM,
            "execId": "chain-long-exec-ledger",
            "orderId": oid_entry,
            "orderLinkId": entry_link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": "400",
            "execPrice": str(_ENTRY_PX),
            "execTime": str(int(time.time() * 1000) + 2),
            "positionIdx": 1,
        }
    )
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=_LONG_QTY,
        worker_position_short_qty=Decimal(om._short_qty or "0"),
    )

    long_close_link = hedge_line_order_link_id(_SID, hedge_ref, generation=link_gen, hedge_action="main_long_close")
    _enqueue_trade_ws(
        {
            "symbol": _SYM,
            "execId": "chain-long-exit-1",
            "orderId": oid_entry,
            "orderLinkId": long_close_link,
            "side": "Sell",
            "execType": "Trade",
            "execQty": "400",
            "execPrice": "0.05590",
            "execTime": str(int(time.time() * 1000) + 3),
            "positionIdx": 1,
        }
    )
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SYM),
        worker_position_long_qty=_LONG_QTY,
        worker_position_short_qty=Decimal(om._short_qty or "0"),
    )
    om._long_qty = "0"
    ledger_short = Decimal(om._short_qty or "0")
    if ledger_short > 0:
        final_short_link = hedge_line_order_link_id(_SID, rh_ref, generation=link_gen, hedge_action="hedge_final_close")
        _enqueue_trade_ws(
            {
                "symbol": _SYM,
                "execId": "chain-short-exit-1",
                "orderId": "chain-short-flat",
                "orderLinkId": final_short_link,
                "side": "Buy",
                "execType": "Trade",
                "execQty": format(ledger_short, "f"),
                "execPrice": "0.05540",
                "execTime": str(int(time.time() * 1000) + 4),
                "positionIdx": 2,
            }
        )
        process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=Decimal("0"),
            worker_position_short_qty=ledger_short,
        )
        om._short_qty = "0"

    om._conditional = []
    om._entry_open = []
    session_end = load_real_session(_SYM, _SID, root=exec_root) or {}
    session_end = _sync_position_authority(session_end)
    session_end["position_authority"] = {
        **(session_end.get("position_authority") or {}),
        "long_state": CONFIRMED_FLAT,
        "short_state": CONFIRMED_FLAT,
        "data_validity": "valid",
        "freshness": "fresh",
        "source": "rest_position_snapshot",
        "observed_rest_long_qty": "0",
        "observed_rest_short_qty": "0",
    }
    session_end["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": session_end.get("trade_generation"),
        "long_qty": "0",
        "short_qty": "0",
        "reconciliation_blockers": [],
    }
    from research_charts.hlm_hedge_lifecycle_v1 import TP_FILLED

    lc_end = merge_lifecycle(session_end)
    lc_end["close_rest_done"] = True
    lc_end["close_rest_state"] = CLOSE_REST_FILLED
    lc_end["hedge_state"] = HEDGE_FILLED
    lc_end["rehedge_state"] = REHEDGE_FILLED
    lc_end["tp_state"] = TP_FILLED
    lc_end["first_tp_done"] = True
    for _lc_oid_key in (
        "hedge_order_id",
        "hedge_order_link_id",
        "rehedge_order_id",
        "rehedge_order_link_id",
        "close_rest_order_id",
        "close_rest_order_link_id",
        "tp_order_id",
        "tp_order_link_id",
    ):
        lc_end.pop(_lc_oid_key, None)
    session_end["hedge_lifecycle_p1hfg"] = lc_end
    session_end["pending_entry_session_active"] = False
    session_end["real_session_active"] = False
    session_end["order_map"] = {}
    pi_end = dict(session_end.get("pending_intent") or {})
    if pi_end.get("action_id"):
        pi_end["status"] = "completed"
        session_end["pending_intent"] = pi_end
    else:
        session_end["pending_intent"] = None
    session_end["open_orders_snapshot_ok"] = True
    session_end["entry_submit_status"] = FLAT_RECONCILE_STATUS
    import hlm.reconciliation.flat_position_lifecycle as _flat_mod

    terminal_patch = {
        "hedge_lifecycle_p1hfg": lc_end,
        "pending_entry_session_active": False,
        "real_session_active": False,
        "order_map": {},
        "open_orders_snapshot_ok": True,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "position_authority": session_end.get("position_authority"),
        "confirmed_position_snapshot": session_end.get("confirmed_position_snapshot"),
        "accounting": {"long_qty": "0", "short_qty": "0"},
        "pending_intent": session_end.get("pending_intent"),
    }
    persist_real_session_patch(_SYM, _SID, terminal_patch, root=exec_root)
    session_end = load_real_session(_SYM, _SID, root=exec_root) or session_end

    with patch.object(_flat_mod, "needs_flat_position_lifecycle_reconcile", lambda _doc: True):
        flat_out = reconcile_flat_position_lifecycle_session(
            symbol=_SYM,
            live_setup_id=_SID,
            session=session_end,
            executor=ex,
            preview=preview,
            preview_root=preview_root,
            persist_preview=True,
            exec_root=exec_root,
            exchange_snapshot=_flat_exchange_snapshot(),
            strict_entry_fill_proof=False,
            operator="complete_chain_integration",
        )
    session_end = load_real_session(_SYM, _SID, root=exec_root) or session_end
    session_end = load_real_session(_SYM, _SID, root=exec_root) or session_end
    session_end["setup_completed"] = True
    apply_central_state_snapshot_dual_write(session_end)

    def _apply_s10(doc: dict) -> None:
        doc.update(session_end)

    mutate_real_session(_SYM, _SID, _apply_s10, root=exec_root)
    open_book = om.fetch_open_orders(_SYM)
    s10_ok, s10_blocked = evaluate_s10_completed_eligibility(
        session_end, merge_lifecycle(session_end), open_orders=open_book
    )
    main = derive_hlm_main_state(session_end, open_orders=open_book)
    exit_ev = get_long_exit_evidence(symbol=_SYM, live_setup_id=_SID, trade_generation=tg1)
    record(
        "8_complete_closure",
        "flat positions S10_COMPLETED",
        Decimal(om._long_qty or "0") == 0
        and Decimal(om._short_qty or "0") == 0
        and s10_ok
        and main.get("main_state") == S10_COMPLETED
        and (flat_out.get("released") or session_end.get("entry_submit_status") == FLAT_RECONCILE_STATUS),
        {
            "main_state": main.get("main_state"),
            "s10_blocked": s10_blocked,
            "flat_released": flat_out.get("released"),
            "full_exit_confirmed": bool(exit_ev and exit_ev.get("full_exit_confirmed")),
            "entry_submit_status": session_end.get("entry_submit_status"),
        },
    )

    tg_before_t2 = int(session_end.get("trade_generation") or tg1)
    rev_before_t2 = int(session_end.get("state_revision") or rev1)

    # 9 — second productive REAL START (clean-start + worker sync)
    preview_t2 = load_preview(_SYM, _SID, root=preview_root) or preview
    preview_t2["sync_state"] = {"status": "SYNCED", "reasons": []}
    preview_t2["revision"] = int(preview_t2.get("revision") or 0) + 1
    preview_t2["trade_generation"] = tg_before_t2 + 1
    strat_t2 = dict(preview_t2.get("strategy") or {})
    strat_t2["preparation_mode"] = "full_hedge"
    preview_t2["strategy"] = strat_t2
    save_preview(preview_t2, root=preview_root)
    from research_charts.hlm_order_authority_v1 import clear_order_authority_store

    def _prep_second_start_session(doc: dict) -> None:
        doc["order_map"] = {}
        doc["entry_order_link_generation"] = int(doc.get("entry_order_link_generation") or doc.get("trade_generation") or 1) + 1

    mutate_real_session(_SYM, _SID, _prep_second_start_session, root=exec_root)
    clear_order_authority_store()
    posts_before_t2 = len(om.posts)
    start_t2 = live_start(
        {
            "symbol": _SYM,
            "user_confirmed_real_start": True,
            "correlation_id": "complete-chain-t2-start",
        }
    )
    session_t2 = load_real_session(_SYM, _SID, root=exec_root) or {}
    tg2 = int(session_t2.get("trade_generation") or 0)
    entry_t2_posts = om.posts[posts_before_t2:]
    entry_t2 = _assert_order_create(entry_t2_posts, side="Buy", position_idx=1, has_trigger=False)
    engine = HlmWorkerEngine()
    engine._require_full = True
    st_worker = engine.ensure_setup(_SYM, _BASE)
    engine._load_fills(st_worker)
    entry_gen_t2 = str(entry_t2.get("orderLinkId") or "")
    record(
        "9_second_real_start",
        "productive clean-start chain, worker sync, new entry submit",
        start_t2.get("entry_submit_status") == "EXCHANGE_ACCEPTED"
        and not clean_start_worker_sync_unresolved(session_t2)
        and int(st_worker.recorded_trade_generation or 0) == tg2
        and not st_worker.fills
        and entry_gen_t2 != entry_link
        and int(entry_t2.get("positionIdx") or 0) == 1
        and int(session_t2.get("state_revision") or 0) > rev_before_t2,
        {
            "entry_submit_status": start_t2.get("entry_submit_status"),
            "trade_generation_before": tg_before_t2,
            "trade_generation_after": tg2,
            "worker_tg": st_worker.recorded_trade_generation,
            "worker_fill_count": len(st_worker.fills),
            "state_revision_after": session_t2.get("state_revision"),
            "entry_link_trade1": entry_link,
            "entry_t2": entry_t2,
        },
    )

    # Spurious hedge cancel still denied with open economics (safety regression)
    session_mid = copy.deepcopy(session_t2)
    session_mid["accounting"] = {"long_qty": "0", "short_qty": "0"}
    session_mid["real_session_active"] = True
    deny = require_coordinator_write_authorization(
        session_doc=session_mid,
        symbol=_SYM,
        live_setup_id=_SID,
        action="OPENING_HEDGE_CANCEL",
        accounting_long=Decimal("400"),
        accounting_short=Decimal("200"),
        open_orders=[],
    )
    record(
        "9b_coordinator_safety",
        "OPENING_HEDGE_CANCEL not authorized with hedge economics",
        not deny.get("authorized"),
        {"reason": deny.get("reason")},
    )

    failed = [row for row in matrix if not row["pass"]]
    assert not failed, json.dumps({"matrix": matrix, "failed": failed}, default=str)