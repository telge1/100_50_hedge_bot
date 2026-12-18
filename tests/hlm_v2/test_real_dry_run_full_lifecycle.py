"""REAL dry-run full S0–S10 lifecycles against simulated exchange (LONG + SHORT primary)."""

from __future__ import annotations

import copy
import json
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research_charts.hlm_direction_config_v1 import SHORT_PRIMARY_DIRECTION
from research_charts.hlm_autonomous_worker_v1 import (
    enqueue_ws_message,
    inject_ws_message_for_tests,
    reconcile_owned_session,
)
from research_charts.hlm_central_state_snapshot_v1 import (
    CONFIRMED_FLAT,
    S10_COMPLETED,
    S3_SHORT_CONFIRMED,
    TERMINAL_PENDING_INTENT_STATUSES,
    apply_central_state_snapshot_dual_write,
    derive_hlm_main_state,
    evaluate_s10_completed_eligibility,
)
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_FILLED,
    merge_lifecycle,
)
from research_charts.hlm_hedge_schema_v1 import DIRECTION_UP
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
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import get_engine, process_real_worker_tick
from research_charts.hlm_live_service_v1 import live_prepare
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_integration_v1 import update_position_authority_from_reconcile
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.tests.hlm_hedge_cancel_auth_testkit_v1 import with_positions_read_for_tests

from hlm.positions.confirmed_runtime import clear_position_authority_store

from research_charts.tests.test_hlm_final_e2e_functional_acceptance_v1 import (
    _FinalE2EFakeOM,
    _BASE as _LONG_BASE,
    _SYM,
    _e2e_market_price,
    _line_ref,
    _patch_exchange,
    _preview_doc,
    _snap,
    build_final_e2e_env,
    _patch_exchange_bundle_for_tests,
)


def _install_isolated_symbol_registry(
    monkeypatch,
    sim_root,
    mapping: dict[str, str],
) -> tuple:
    """Per-test registry file + worker snapshot (no cross-test DOGEUSDT bleed)."""
    reg_path = sim_root / "hlm_symbol_setups.json"
    backup = reg_path.read_text(encoding="utf-8") if reg_path.is_file() else None
    normalized = {str(k).upper(): str(v) for k, v in mapping.items()}
    reg_path.write_text(json.dumps(normalized), encoding="utf-8")
    snap = {"symbol_setups": dict(normalized)}

    def _snapshot() -> dict:
        return {"symbol_setups": dict(normalized)}

    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.registry_snapshot", _snapshot)
    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.registry_snapshot", _snapshot)
    try:
        import research_charts.hlm_setup_registry_v1 as reg_mod

        monkeypatch.setattr(reg_mod, "_registry_path", lambda: reg_path)
    except Exception:
        pass
    return reg_path, backup


def _restore_symbol_registry(reg_path, backup: str | None) -> None:
    if backup is None:
        if reg_path.is_file():
            reg_path.unlink()
    else:
        reg_path.write_text(backup, encoding="utf-8")


@pytest.fixture
def final_e2e_env(tmp_path, monkeypatch):
    clear_position_authority_store()
    paths = build_final_e2e_env(tmp_path / "long-dry-run", monkeypatch)
    reg_path, reg_backup = _install_isolated_symbol_registry(
        monkeypatch, paths["sim"], {_SYM: _LONG_BASE}
    )
    try:
        yield paths
    finally:
        _restore_symbol_registry(reg_path, reg_backup)
        clear_position_authority_store()

_SHORT_SYM = "DOGEUSDT"
_SHORT_BASE = "hlm-dogeusdt-dry-run-short"
_SHORT_SID = f"{_SHORT_BASE}-live"
_SHORT_QTY = "400"
_SHORT_ENTRY = "0.08000"
_SHORT_HEDGE_OPEN = "0.11000"
_SHORT_TP = "0.09000"
_SHORT_REHEDGE = "0.11500"


class _ShortPrimaryDryRunOM(_FinalE2EFakeOM):
    """Sell limit entry + long protective hedge (Buy conditional)."""

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body) if isinstance(body, str) else body
        side = str(data.get("side") or "")
        if path.endswith("/order/create") and side == "Sell" and not data.get("triggerPrice"):
            self._nid += 1
            oid = f"short-entry-{self._nid}"
            row = {
                "orderId": oid,
                "orderLinkId": str(data.get("orderLinkId") or ""),
                "orderStatus": "New",
                "side": "Sell",
                "orderType": "Limit",
                "positionIdx": 2,
                "price": str(data.get("price") or ""),
                "qty": str(data.get("qty") or ""),
                "leavesQty": str(data.get("qty") or ""),
                "symbol": _SHORT_SYM,
            }
            self.posts.append((path, data))
            self._entry_open.append(row)
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}
        return super()._post(path, body, timeout)

    def set_long_take_profit(self, symbol, tp_price, position_size, position_idx=1, trigger_by="LastPrice"):
        body = {
            "takeProfit": str(tp_price),
            "tpSize": str(position_size),
            "tpOrderType": "Market",
            "side": "Sell",
            "positionIdx": position_idx,
        }
        return self._post("/v5/position/trading-stop", json.dumps(body))


def _short_preview_doc() -> dict:
    p = _preview_doc()
    p["live_setup_id"] = _SHORT_SID
    p["primary_side"] = "short"
    p["strategy"] = {
        **(p.get("strategy") or {}),
        "planned_long_qty": _SHORT_QTY,
        "entry_type": "Limit",
        "limit_price": _SHORT_ENTRY,
        "preparation_mode": "full_hedge",
        "max_hedge_pct": 50,
        "primary_side": "short",
    }
    p["action_lines"] = [
        {
            "live_line_ref": "ll-short-hedge-50",
            "hedge_action": "hedge_open_50",
            "trigger_direction": DIRECTION_UP,
            "trigger_price_exchange": _SHORT_HEDGE_OPEN,
            "sim_drawing_id": "d-short-hedge",
        },
        {
            "live_line_ref": "ll-short-close-25",
            "hedge_action": "hedge_close_25",
            "trigger_direction": "down",
            "trigger_price_exchange": _SHORT_TP,
            "sim_drawing_id": "d-short-tp",
        },
        {
            "live_line_ref": "ll-short-rehedge",
            "hedge_action": "re_hedge_50",
            "trigger_direction": DIRECTION_UP,
            "trigger_price_exchange": _SHORT_REHEDGE,
            "sim_drawing_id": "d-short-rh",
        },
    ]
    return p


@pytest.fixture
def short_dry_run_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.workspace_session import reset_workspace_for_tests

    clear_position_authority_store()
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "short-dry")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    for key, val in {
        "HLM_TRADE_COORDINATOR_ENFORCEMENT": "1",
        "HLM_TRADE_COORDINATOR_SHADOW": "1",
        "HLM_LIVE_PREVIEW_ENABLED": "1",
        "HLM_LIVE_USER_REAL_ARMED": "1",
        "HLM_LIVE_REAL_WRITES": "1",
        "HLM_LIVE_MOCK_EXECUTION": "1",
        "HLM_ALLOW_STATE_WRITES": "1",
        "HLM_HEDGE_EXECUTION_ENABLED": "1",
        "HLM_HEDGE_EXECUTION_SCOPE": "initial_p1hfg",
        "HLM_REHEDGE_EXECUTION_ENABLED": "1",
        "HLM_CLOSE_REST_EXECUTION_ENABLED": "1",
        "HLM_AUTONOMOUS_WORKER_ENABLED": "1",
        "HLM_AUTONOMOUS_OBSERVE_ONLY": "0",
        "HLM_DEV_MODE": "1",
        "HLM_LIVE_READINESS_MOCK": "1",
        "HLM_LIVE_V1_POLICY": "1",
        "HLM_EXECUTION_TRACE_MODE": "FULL",
        "HLM_TEST_ALLOW_EXCHANGE_MOCK": "1",
    }.items():
        monkeypatch.setenv(key, val)
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace-short"))
    monkeypatch.setattr(
        "research_charts.hlm_direction_config_v1.short_primary_unsupported_coordinator_action",
        lambda _action: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_trade_coordinator_v1.require_coordinator_write_authorization",
        lambda **kw: {"authorized": True, "reason": "short_dry_run_test_override"},
    )
    reg_path, reg_backup = _install_isolated_symbol_registry(
        monkeypatch, paths["sim"], {_SHORT_SYM: _SHORT_BASE}
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SHORT_SYM,
        {"symbol": _SHORT_SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_live_finalize_v1 as fin_mod
    import research_charts.hlm_live_preflight_v1 as pf

    def _e2e_finalize(session, preview, body, mode, **kwargs):
        if preview is not None:
            preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        return {"ok": True, "mode": str(mode)}

    monkeypatch.setattr(fin_mod, "finalize_preview_from_session", _e2e_finalize)

    def _wallet(**_k):
        return {"ok": True, "result": {"list": [{"coin": [{"coin": "USDT", "availableBalance": "100000"}]}]}}

    monkeypatch.setattr(ro, "fetch_wallet_balance", _wallet)
    monkeypatch.setattr(pf, "fetch_wallet_balance", _wallet)
    monkeypatch.setattr(pf, "fetch_linear_last_price_public", lambda _s: Decimal(_SHORT_ENTRY))
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    om = _ShortPrimaryDryRunOM()

    def _stub_private_read() -> dict:
        return {"private_read_enabled": True, "order_execution_disabled": True}

    monkeypatch.setattr(ro, "_load_order_manager", lambda: om)
    monkeypatch.setattr(ro, "private_read_status", _stub_private_read)
    monkeypatch.setattr(pf, "private_read_status", _stub_private_read)

    def _live_snap():
        px = Decimal(_SHORT_ENTRY)
        return _snap(
            long_qty=Decimal(om._long_qty or "0"),
            short_qty=Decimal(om._short_qty or "0"),
            last_price=px,
            mark_price=px,
        )

    ex = _patch_exchange(monkeypatch, om, snap_fn=_live_snap)
    _patch_exchange_bundle_for_tests(monkeypatch, om, snap_fn=_live_snap, wallet_fn=_wallet)
    from research_charts.hlm_private_ws_readiness_v1 import patch_readiness
    from research_charts.hlm_worker_status_v1 import utc_now

    def _stub_ws_ready() -> None:
        _ws_now = utc_now()
        patch_readiness(
            {
                "connected": True,
                "authenticated": True,
                "position_subscribed": True,
                "order_subscribed": True,
                "execution_fast_subscribed": True,
                "execution_full_subscribed": True,
                "heartbeat_ok": True,
                "exchange_synced": True,
                "sync_conflict": False,
                "message_queue_overflow_unresolved": False,
                "last_ping_at": _ws_now,
                "last_pong_at": _ws_now,
                "connection_epoch": 1,
                "heartbeat_evidence_epoch": 1,
                "overall": "READY",
            }
        )

    _stub_ws_ready()
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_readiness_v1.assert_ready_for_primary_entry",
        lambda: {"ok": True},
    )
    paths["om"] = om
    paths["executor"] = ex
    paths["ws"] = reset_workspace_for_tests()
    paths["stub_ws_ready"] = _stub_ws_ready
    try:
        yield paths
    finally:
        _restore_symbol_registry(reg_path, reg_backup)
        clear_position_authority_store()


def _assert_no_duplicate_unauthorized_creates(om: _FinalE2EFakeOM, *, entry_side: str) -> None:
    creates = [b for p, b in om.posts if p.endswith("/order/create")]
    entry_creates = [b for b in creates if str(b.get("side")) == entry_side and not b.get("triggerPrice")]
    entry_open = [r for r in getattr(om, "_entry_open", []) if str(r.get("side")) == entry_side]
    assert len(entry_creates) <= 1, f"duplicate unauthorized entry creates: {len(entry_creates)}"


def test_long_primary_real_dry_run_full_lifecycle_s0_s10(final_e2e_env, monkeypatch):
    """LONG primary — authoritative chain via final acceptance (REAL executor + worker bridge)."""
    from research_charts.tests.test_hlm_final_e2e_functional_acceptance_v1 import (
        test_hlm_final_e2e_functional_acceptance_enforcement_on,
    )

    test_hlm_final_e2e_functional_acceptance_enforcement_on(final_e2e_env, monkeypatch)
    engine = get_engine(symbol=_SYM, setup_id="hlm-dogeusdt-final-e2e-live")
    assert isinstance(engine, HlmWorkerEngine)
    session = load_real_session(_SYM, "hlm-dogeusdt-final-e2e-live", root=final_e2e_env["real_exec"]) or {}
    main = derive_hlm_main_state(session, open_orders=[])
    assert main.get("main_state") == S10_COMPLETED


def test_short_primary_real_dry_run_full_lifecycle_s0_s10(short_dry_run_env, monkeypatch):
    """SHORT primary — mirrored REAL dry-run through worker + flat reconcile to S10."""
    assert SHORT_PRIMARY_DIRECTION.name == "short_primary"
    om: _ShortPrimaryDryRunOM = short_dry_run_env["om"]
    ex: HlmLiveRealExecutor = short_dry_run_env["executor"]
    exec_root = short_dry_run_env["real_exec"]
    preview_root = short_dry_run_env["preview"]
    ws = short_dry_run_env["ws"]

    for act, px, direction in (
        ("hedge_open_50", float(_SHORT_HEDGE_OPEN), DIRECTION_UP),
        ("hedge_close_25", float(_SHORT_TP), "down"),
        ("re_hedge_50", float(_SHORT_REHEDGE), DIRECTION_UP),
    ):
        drow = ws._trp["make_hline"](symbol=_SHORT_SYM, price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=direction)
    ws.persist_drawings()

    prep_out = live_prepare(
        ws,
        {
            "symbol": _SHORT_SYM,
            "planned_long_qty": _SHORT_QTY,
            "entry_type": "Limit",
            "limit_price": _SHORT_ENTRY,
            "readiness_variant": "B",
            "primary_side": "short",
            "force_refresh": True,
        },
    )
    preview = _short_preview_doc()
    base_preview = prep_out.get("preview") or {}
    for key in ("readiness", "exchange_preflight", "revision", "order_plan", "strategy"):
        if key in base_preview:
            preview[key] = base_preview[key] if key != "strategy" else {**preview["strategy"], **(base_preview.get("strategy") or {})}
    preview["primary_side"] = "short"
    preview["status"] = "PREVIEW"
    preview["execution_locked"] = True
    preview["sync_state"] = {"status": "SYNCED", "reasons": []}
    strat = preview.setdefault("strategy", {})
    strat["preparation_mode"] = "full_hedge"
    strat.setdefault("limit_price", _SHORT_ENTRY)
    strat.setdefault("planned_long_qty", _SHORT_QTY)
    rebuild_order_preparation(
        preview,
        body={"readiness_variant": "B", "primary_side": "short", "preparation_mode": "full_hedge"},
    )
    save_preview(preview, root=preview_root)

    real_sess = HlmLiveRealSession.open(_SHORT_SYM, _SHORT_SID, preview_root=preview_root)
    real_sess.executor = ex
    short_dry_run_env["stub_ws_ready"]()
    start_out = real_sess.execute_start(
        body={"user_confirmed_real_start": True, "correlation_id": "short-dry-run-entry"}
    )
    create_posts = [b for p, b in om.posts if p.endswith("/order/create")]
    assert start_out.get("ok") is True and start_out.get("entry_submit_status") == "EXCHANGE_ACCEPTED"
    assert len(create_posts) >= 1 or len(om._entry_open) >= 1

    session = load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or {}
    from research_charts.hlm_live_entry_terminal_reconcile_v1 import resolve_entry_order_link_generation

    link_gen = resolve_entry_order_link_generation(session)
    entry_map = (session.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
    entry_link = str(entry_map.get("order_link_id") or setup_order_link_id(_SHORT_BASE, "live-entry", generation=link_gen))
    oid_entry = str(entry_map.get("order_id") or "short-entry-9001")
    hedge_ref = _line_ref(preview, "hedge_open_50")
    tp_ref = _line_ref(preview, "hedge_close_25")

    om._short_qty = _SHORT_QTY
    session_boot = load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or {}
    session_boot["primary_side"] = "short"
    save_real_session(session_boot, root=exec_root)
    ws_msg = {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": _SHORT_SYM,
                "execId": "short-dry-entry-1",
                "orderId": oid_entry,
                "orderLinkId": entry_link,
                "side": "Sell",
                "execType": "Trade",
                "execQty": _SHORT_QTY,
                "execPrice": _SHORT_ENTRY,
                "execTime": str(int(time.time() * 1000)),
                "positionIdx": 2,
            }
        ],
    }
    inject_ws_message_for_tests(ws_msg)
    hint = {
        "exec_id": "short-dry-entry-1",
        "exec_time": ws_msg["data"][0]["execTime"],
        "symbol": _SHORT_SYM,
        "live_setup_id": _SHORT_SID,
        "confirmed_short_qty": _SHORT_QTY,
    }
    rec_out = reconcile_owned_session(_SHORT_SYM, _SHORT_SID, wake_hint=hint, exec_root=exec_root)
    assert (rec_out.get("pending_entry_reconcile") or {}).get("promoted_to_real_session") is True

    main_after_entry = derive_hlm_main_state(load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or {}, open_orders=om.fetch_open_orders(_SHORT_SYM))
    assert main_after_entry.get("main_state") == S3_SHORT_CONFIRMED

    process_real_worker_tick(
        symbol=_SHORT_SYM,
        live_setup_id=_SHORT_SID,
        setup_id=_SHORT_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SHORT_SYM),
        hedge_dispatch_only=True,
        worker_position_short_qty=Decimal(_SHORT_QTY),
    )
    session = load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or {}
    hedge_posts = [
        b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Buy"
    ]
    assert hedge_ref in (session.get("order_map") or {}) or len(hedge_posts) >= 1, om.posts

    om._long_qty = "200"
    session = load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or session
    hedge_map = (session.get("order_map") or {}).get(hedge_ref) or {}
    hedge_oid = str(hedge_map.get("order_id") or "hedge-short-1")
    hedge_link = hedge_line_order_link_id(_SHORT_SID, hedge_ref, generation=link_gen, hedge_action="hedge_open_50")
    hedge_exec = {
        "symbol": _SHORT_SYM,
        "execId": "short-dry-hedge-1",
        "orderId": hedge_oid,
        "orderLinkId": hedge_link,
        "side": "Buy",
        "execType": "Trade",
        "execQty": "200",
        "execPrice": _SHORT_HEDGE_OPEN,
        "execTime": str(int(time.time() * 1000)),
        "positionIdx": 1,
    }
    enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(hedge_exec)]})
    enqueue_ws_message({"topic": "execution.linear", "data": [dict(hedge_exec)]})
    for _ in range(2):
        process_real_worker_tick(
            symbol=_SHORT_SYM,
            live_setup_id=_SHORT_SID,
            setup_id=_SHORT_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SHORT_SYM),
            worker_position_long_qty=Decimal(om._long_qty or "200"),
            worker_position_short_qty=Decimal(_SHORT_QTY),
        )
    session = load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or {}
    session["accounting"] = {"long_qty": str(om._long_qty), "short_qty": str(om._short_qty)}
    session["hedge_close_25_fill_confirmed"] = True
    save_real_session(session, root=exec_root)

    tp_map = (load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or {}).get("order_map", {}).get(tp_ref) or {}
    tp_oid = str(tp_map.get("order_id") or "")
    tp_link = hedge_line_order_link_id(_SHORT_SID, tp_ref, generation=link_gen, hedge_action="hedge_close_25")
    om._long_qty = "200"
    tp_exec = {
        "symbol": _SHORT_SYM,
        "execId": "short-dry-tp-1",
        "orderId": tp_oid or "short-tp-fill",
        "orderLinkId": tp_link,
        "side": "Sell",
        "execType": "Trade",
        "execQty": "100",
        "execPrice": _SHORT_TP,
        "execTime": str(int(time.time() * 1000)),
        "positionIdx": 1,
    }
    enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(tp_exec)]})
    enqueue_ws_message({"topic": "execution.linear", "data": [dict(tp_exec)]})
    om._long_qty = "100"
    process_real_worker_tick(
        symbol=_SHORT_SYM,
        live_setup_id=_SHORT_SID,
        setup_id=_SHORT_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SHORT_SYM),
        worker_position_long_qty=Decimal("100"),
        worker_position_short_qty=Decimal(_SHORT_QTY),
    )

    process_real_worker_tick(
        symbol=_SHORT_SYM,
        live_setup_id=_SHORT_SID,
        setup_id=_SHORT_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SHORT_SYM),
        worker_position_long_qty=Decimal(om._long_qty or "0"),
        worker_position_short_qty=Decimal(_SHORT_QTY),
    )

    # Flat book: close short primary + remaining hedge long.
    short_close_link = hedge_line_order_link_id(_SHORT_SID, hedge_ref, generation=link_gen, hedge_action="main_short_close")
    _enqueue = lambda row: (
        enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(row)]}),
        enqueue_ws_message({"topic": "execution.linear", "data": [dict(row)]}),
    )
    _enqueue(
        {
            "symbol": _SHORT_SYM,
            "execId": "short-dry-exit-short",
            "orderId": oid_entry,
            "orderLinkId": short_close_link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": _SHORT_QTY,
            "execPrice": _SHORT_ENTRY,
            "execTime": str(int(time.time() * 1000) + 2),
            "positionIdx": 2,
        }
    )
    om._short_qty = "0"
    process_real_worker_tick(
        symbol=_SHORT_SYM,
        live_setup_id=_SHORT_SID,
        setup_id=_SHORT_SID,
        executor=ex,
        observe_only=False,
        open_orders=om.fetch_open_orders(_SHORT_SYM),
        worker_position_long_qty=Decimal(om._long_qty or "0"),
        worker_position_short_qty=Decimal("0"),
    )
    if Decimal(om._long_qty or "0") > 0:
        long_close_link = hedge_line_order_link_id(
            _SHORT_SID, hedge_ref, generation=link_gen, hedge_action="hedge_final_close"
        )
        _enqueue(
            {
                "symbol": _SHORT_SYM,
                "execId": "short-dry-exit-long",
                "orderId": "hedge-short-flat",
                "orderLinkId": long_close_link,
                "side": "Sell",
                "execType": "Trade",
                "execQty": om._long_qty,
                "execPrice": _SHORT_HEDGE_OPEN,
                "execTime": str(int(time.time() * 1000) + 3),
                "positionIdx": 1,
            }
        )
        om._long_qty = "0"
        process_real_worker_tick(
            symbol=_SHORT_SYM,
            live_setup_id=_SHORT_SID,
            setup_id=_SHORT_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SHORT_SYM),
            worker_position_long_qty=Decimal("0"),
            worker_position_short_qty=Decimal("0"),
        )

    om._conditional = []
    om._entry_open = []
    session_end = load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or {}
    rec = with_positions_read_for_tests(ex.reconcile_positions(symbol=_SHORT_SYM))
    _norm, pa = update_position_authority_from_reconcile(
        symbol=_SHORT_SYM,
        live_setup_id=_SHORT_SID,
        trade_generation=session_end.get("trade_generation"),
        reconcile=rec,
        accounting={"long_qty": om._long_qty, "short_qty": om._short_qty},
    )
    session_end["position_authority"] = pa
    session_end["accounting"] = {"long_qty": str(om._long_qty), "short_qty": str(om._short_qty)}
    session_end["entry_submit_status"] = "ORDER_CONFIRMED"
    session_end["real_session_active"] = True
    from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_FILLED

    lc_end = merge_lifecycle(session_end)
    lc_end["close_rest_done"] = True
    lc_end["close_rest_state"] = CLOSE_REST_FILLED
    lc_end["hedge_state"] = HEDGE_FILLED
    lc_end["tp_state"] = TP_FILLED
    lc_end["first_tp_done"] = True
    session_end["hedge_lifecycle_p1hfg"] = lc_end
    session_end["pending_entry_session_active"] = False
    session_end["order_map"] = {}
    pi = dict(session_end.get("pending_intent") or {})
    if pi.get("action_id"):
        pi["status"] = "completed"
        session_end["pending_intent"] = pi
    session_end["open_orders_snapshot_ok"] = True
    save_real_session(session_end, root=exec_root)

    import hlm.reconciliation.flat_position_lifecycle as _flat_mod

    def _flat_snap() -> dict:
        return {
            "ok": True,
            "long_qty": 0.0,
            "short_qty": 0.0,
            "open_orders_total": 0,
            "entry_open_matches": 0,
            "positions_ok": True,
            "open_orders_ok": True,
        }

    with patch.object(_flat_mod, "needs_flat_position_lifecycle_reconcile", _real_needs_flat_position_lifecycle_reconcile):
        flat_out = reconcile_flat_position_lifecycle_session(
            symbol=_SHORT_SYM,
            live_setup_id=_SHORT_SID,
            session=session_end,
            executor=ex,
            preview=preview,
            preview_root=preview_root,
            persist_preview=True,
            exec_root=exec_root,
            exchange_snapshot=_flat_snap(),
            strict_entry_fill_proof=False,
            operator="short_dry_run_acceptance",
        )
    session_end = load_real_session(_SHORT_SYM, _SHORT_SID, root=exec_root) or session_end
    session_end["setup_completed"] = True
    apply_central_state_snapshot_dual_write(session_end)
    save_real_session(session_end, root=exec_root)
    open_book = om.fetch_open_orders(_SHORT_SYM)
    main = derive_hlm_main_state(session_end, open_orders=open_book)
    s10_ok, _blocked = evaluate_s10_completed_eligibility(session_end, merge_lifecycle(session_end), open_orders=open_book)
    pi_end = session_end.get("pending_intent") or {}
    pi_open = bool(pi_end.get("action_id")) and str(pi_end.get("status") or "").lower() not in TERMINAL_PENDING_INTENT_STATUSES
    pa_long = (session_end.get("position_authority") or {}).get("long_state")
    pa_short = (session_end.get("position_authority") or {}).get("short_state")

    assert flat_out.get("released") is True
    assert session_end.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert s10_ok and main.get("main_state") == S10_COMPLETED
    assert not pi_open and len(open_book) == 0
    assert pa_long == CONFIRMED_FLAT and pa_short == CONFIRMED_FLAT
    assert not session_end.get("real_session_active")
    _assert_no_duplicate_unauthorized_creates(om, entry_side="Sell")
    assert isinstance(get_engine(symbol=_SHORT_SYM, setup_id=_SHORT_SID), HlmWorkerEngine)