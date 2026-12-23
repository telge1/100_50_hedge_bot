"""TG58 — persist dynamic_exits_armed via P1HFG owned-key set (BE overlay round trip)."""

from __future__ import annotations

import copy
import json
from decimal import Decimal

import pytest

from research_charts.hlm_live_real_be_exit_overlay_v1 import (
    append_real_be_exit_overlays,
    combined_be_for_real_session,
    confirmed_exit_price,
)
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    arm_dynamic_exits_on_session,
    bind_manual_override_meta,
    build_real_exit_levels,
    clear_manual_overrides_on_confirmed_fill,
    exit_targets_from_plan,
    plan_real_dynamic_exit_sync,
)
from research_charts.hlm_live_real_store_v1 import (
    SESSION_PATCH_UNSET,
    load_real_session,
    persist_real_session_patch,
    resolve_real_exec_dir,
    save_real_session,
)
from research_charts.hlm_live_real_worker_bridge_v1 import (
    _P1HFG_WORKER_OWNED_SESSION_KEYS,
    _WS_INGEST_SESSION_OWNED_KEYS,
    _CLOSURE_SESSION_OWNED_KEYS,
    _persist_owned_session_field_delta,
    _session_owned_field_patch,
    _snapshot_session_owned_fields,
)
from research_charts.hlm_setup_ledger_v1 import replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_LT_PX = "0.04888"
_SL_PX = "0.04888"
_FILL_HEDGE = [{"action": "hedge_open_50"}]


@pytest.fixture
def tg58_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield


def _leg(name: str, px: str, oid: str) -> dict:
    return {
        "leg": name,
        "confirmed_price": px,
        "exchange_confirmed_price": px,
        "requested_normalized_price": px,
        "confirmation_status": "exchange_confirmed",
        "order_id": oid,
        "native_order_bound": True,
    }


def _tg61_initial_session(*, dynamic_flag: bool | None = None) -> dict:
    """TG61-shaped post-hedge session without pre-seeding dynamic_exits_armed."""
    doc = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 61,
        "real_session_active": True,
        "manual_exit_overrides": {},
        "manual_exit_override_meta": {},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "schema": "hlm_confirmed_position_snapshot_v1",
            "ledger_revision": "7",
            "long_qty": "500",
            "short_qty": "250",
            "long_avg": "0.04866",
            "short_avg": "0.04861",
            "position_revision": "r61",
            "fees_paid": "0",
            "realized_gross_pnl": "0",
            "funding_net": "0",
        },
        "hedge_lifecycle_p1hfg": {"hedge_cum_filled_qty": "250"},
        "execution_accounting_pending": {},
        "accounting": {"long_qty": "500", "short_qty": "250"},
        "exit_legs": {
            "long_tp": _leg("long_tp", _LT_PX, "tp-oid"),
            "short_sl": _leg("short_sl", _SL_PX, "sl-oid"),
        },
        "applied_exit_revision": "R61",
        "order_map": {},
        "position_authority": {},
    }
    if dynamic_flag is not None:
        doc["dynamic_exits_armed"] = dynamic_flag
    return doc


def _overlay_kinds(rows: list) -> set[str]:
    return {str((r.get("metadata") or {}).get("hlm_exit_kind") or "") for r in rows}


def _overlay_by_kind(rows: list, kind: str) -> dict | None:
    for row in rows:
        if (row.get("metadata") or {}).get("hlm_exit_kind") == kind:
            return row
    return None


def _persist_post_fill_owned_delta(sess: dict) -> None:
    baseline = _snapshot_session_owned_fields(sess, _WS_INGEST_SESSION_OWNED_KEYS)
    armed = copy.deepcopy(sess)
    arm_dynamic_exits_on_session(armed, fills=_FILL_HEDGE)
    _persist_owned_session_field_delta(
        _SYM,
        _LIVE,
        before=baseline,
        after=armed,
        keys=_WS_INGEST_SESSION_OWNED_KEYS,
    )


def test_ownership_tuple_includes_dynamic_exits_armed():
    assert "dynamic_exits_armed" in _P1HFG_WORKER_OWNED_SESSION_KEYS
    assert "dynamic_exits_armed" in _WS_INGEST_SESSION_OWNED_KEYS
    assert "dynamic_exits_armed" in _CLOSURE_SESSION_OWNED_KEYS


def test_tg61_baseline_repro_owned_diff_persisted_flag_and_overlays(tg58_env):
    root = resolve_real_exec_dir()
    tick = _tg61_initial_session()
    assert "dynamic_exits_armed" not in tick
    save_real_session(tick, root=root)
    tick = load_real_session(_SYM, _LIVE, root=root) or {}
    _persist_post_fill_owned_delta(tick)
    disk = load_real_session(_SYM, _LIVE, root=root) or {}
    assert disk.get("dynamic_exits_armed") is True
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_BASE, session=disk)
    kinds = _overlay_kinds(overlays)
    assert {"combined_be", "long_tp", "short_sl"}.issubset(kinds)
    be_row = _overlay_by_kind(overlays, "combined_be")
    lt_row = _overlay_by_kind(overlays, "long_tp")
    sl_row = _overlay_by_kind(overlays, "short_sl")
    assert be_row is not None and float(be_row["price"]) > 0
    assert lt_row is not None and str(lt_row.get("axis_price_label") or lt_row["price"]) == _LT_PX
    assert sl_row is not None and str(sl_row.get("axis_price_label") or sl_row["price"]) == _SL_PX
    be_doc = combined_be_for_real_session(disk, hedge_setup_id=_BASE, symbol=_SYM)
    assert be_doc and be_doc.get("price")


def test_second_arm_after_reload_is_noop(tg58_env):
    root = resolve_real_exec_dir()
    save_real_session(_tg61_initial_session(), root=root)
    tick = load_real_session(_SYM, _LIVE, root=root) or {}
    _persist_post_fill_owned_delta(tick)
    reload = load_real_session(_SYM, _LIVE, root=root) or {}
    assert arm_dynamic_exits_on_session(reload, fills=_FILL_HEDGE) is False
    assert reload.get("dynamic_exits_armed") is True


def test_production_sequence_initial_through_reload_overlays(tg58_env):
    root = resolve_real_exec_dir()
    initial = _tg61_initial_session()
    assert initial.get("dynamic_exits_armed") is None
    save_real_session(initial, root=root)
    pre = load_real_session(_SYM, _LIVE, root=root) or {}
    overlays_initial = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_BASE, session=pre)
    assert "combined_be" not in _overlay_kinds(overlays_initial)
    _persist_post_fill_owned_delta(pre)
    post = load_real_session(_SYM, _LIVE, root=root) or {}
    assert post.get("dynamic_exits_armed") is True
    reloaded = load_real_session(_SYM, _LIVE, root=root) or {}
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_BASE, session=reloaded)
    kinds = _overlay_kinds(overlays)
    assert {"combined_be", "long_tp", "short_sl"}.issubset(kinds)
    assert confirmed_exit_price(reloaded, "long_tp") == _LT_PX
    assert confirmed_exit_price(reloaded, "short_sl") == _SL_PX


def test_dynamic_phase_stable_100_ticks_with_manual_amend(tg58_env):
    root = resolve_real_exec_dir()
    save_real_session(_tg61_initial_session(), root=root)
    tick = load_real_session(_SYM, _LIVE, root=root) or {}
    _persist_post_fill_owned_delta(tick)
    doc = load_real_session(_SYM, _LIVE, root=root) or {}
    bind_manual_override_meta(doc, leg="long_tp", price="0.04901")
    bind_manual_override_meta(doc, leg="short_sl", price="0.04895")
    persist_real_session_patch(
        _SYM,
        _LIVE,
        {
            "manual_exit_overrides": doc.get("manual_exit_overrides"),
            "manual_exit_override_meta": doc.get("manual_exit_override_meta"),
            "exit_legs": doc.get("exit_legs"),
        },
        root=root,
    )
    for _ in range(100):
        tick = load_real_session(_SYM, _LIVE, root=root) or {}
        assert tick.get("dynamic_exits_armed") is True
        assert arm_dynamic_exits_on_session(tick, fills=_FILL_HEDGE) is False
        snap = _snapshot_session_owned_fields(tick, _WS_INGEST_SESSION_OWNED_KEYS)
        worker = copy.deepcopy(tick)
        worker.setdefault("hlm_main_state", "steady")
        _persist_owned_session_field_delta(
            _SYM,
            _LIVE,
            before=snap,
            after=worker,
            keys=_WS_INGEST_SESSION_OWNED_KEYS,
        )
        final = load_real_session(_SYM, _LIVE, root=root) or {}
        assert final.get("dynamic_exits_armed") is True
        assert final.get("manual_exit_overrides", {}).get("long_tp") == "0.04901"
        assert final.get("manual_exit_overrides", {}).get("short_sl") == "0.04895"


def test_subsequent_fill_clears_overrides_and_replans_be(tg58_env, monkeypatch):
    from research_charts.hlm_simulation_accounting_v1 import fixture_doge_ref_a

    from hlm.strategy.break_even import CombinedBreakEvenResult

    be_new = "0.04890"

    def _be(acct, snapshot, *, calculated_at: str):
        return CombinedBreakEvenResult(
            price=Decimal(be_new),
            calculation_status="ok",
            accounting_status="ok",
            calculation_revision="tg58-fill",
            calculated_at=calculated_at,
            fees_paid=Decimal("0"),
            fees_exit_at_be=Decimal("0"),
            realized_gross_pnl=Decimal("0"),
            funding_net=Decimal("0"),
            net_pnl_at_be=Decimal("0"),
            net_pnl_at_mark=None,
            reason=None,
        )

    monkeypatch.setattr("research_charts.hlm_live_real_exit_lifecycle_v1.compute_combined_be", _be)
    monkeypatch.setattr("research_charts.hlm_exit_sync_v1.compute_combined_be", _be)

    root = resolve_real_exec_dir()
    doc = _tg61_initial_session(dynamic_flag=True)
    doc["manual_exit_overrides"] = {"long_tp": "0.04951", "short_sl": "0.04955"}
    save_real_session(doc, root=root)
    sess = load_real_session(_SYM, _LIVE, root=root) or {}
    baseline = _snapshot_session_owned_fields(sess, _WS_INGEST_SESSION_OWNED_KEYS)
    cleared = clear_manual_overrides_on_confirmed_fill(sess, applied_execution_ids=["fill-partial"])
    assert cleared
    ledger = replay_ledger(fixture_doge_ref_a(setup_id=_BASE), hedge_setup_id=_BASE, symbol=_SYM, data_source="TEST")
    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_LIVE,
        session_doc=sess,
        preview={"strategy": {}},
        ledger=ledger,
        position_snapshot=None,
        existing_legs=sess.get("exit_legs") or {},
    )
    assert prep.get("ok") is not False
    sync_plan = prep.get("sync_plan") or {}
    targets = exit_targets_from_plan(sync_plan, prep.get("exit_levels") or {})
    math_be = str((sync_plan.get("combined_be") or {}).get("price") or "")
    assert math_be == be_new
    assert targets.get("long_tp") == targets.get("short_sl")
    extra_patch = {
        "manual_exit_overrides": SESSION_PATCH_UNSET,
        "manual_exit_override_meta": SESSION_PATCH_UNSET,
    }
    _persist_owned_session_field_delta(
        _SYM,
        _LIVE,
        before=baseline,
        after=sess,
        keys=_WS_INGEST_SESSION_OWNED_KEYS,
        extra_patch=extra_patch,
    )
    disk = load_real_session(_SYM, _LIVE, root=root) or {}
    assert disk.get("dynamic_exits_armed") is True
    assert disk.get("manual_exit_overrides") is None
    levels = build_real_exit_levels(session_doc=disk, preview={}, setup_id=_LIVE, symbol=_SYM)
    assert levels.get("long_tp_price") is None
    assert levels.get("short_sl_price") is None
    plan_px = targets.get("long_tp")
    from research_charts.hlm_live_real_exit_leg_v1 import merge_exit_leg_into_store

    def _confirm_replan(d: dict) -> None:
        legs = dict(d.get("exit_legs") or {})
        merge_exit_leg_into_store(legs, "long_tp", _leg("long_tp", plan_px, "tp-oid"))
        merge_exit_leg_into_store(legs, "short_sl", _leg("short_sl", plan_px, "sl-oid"))
        d["exit_legs"] = legs

    from research_charts.hlm_live_real_store_v1 import mutate_real_session

    mutate_real_session(_SYM, _LIVE, _confirm_replan, root=root)
    confirmed = load_real_session(_SYM, _LIVE, root=root) or {}
    assert confirmed.get("dynamic_exits_armed") is True
    assert confirmed_exit_price(confirmed, "long_tp") == plan_px
    assert confirmed_exit_price(confirmed, "short_sl") == plan_px
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_BASE, session=confirmed)
    lt = _overlay_by_kind(overlays, "long_tp")
    sl = _overlay_by_kind(overlays, "short_sl")
    assert lt and str(lt.get("axis_price_label") or lt["price"]) == plan_px
    assert sl and str(sl.get("axis_price_label") or sl["price"]) == plan_px


def test_closure_removes_dynamic_phase(tg58_env):
    root = resolve_real_exec_dir()
    doc = _tg61_initial_session(dynamic_flag=True)
    save_real_session(doc, root=root)
    before = load_real_session(_SYM, _LIVE, root=root) or {}
    after = copy.deepcopy(before)
    after["dynamic_exits_armed"] = False
    after.pop("exit_legs", None)
    after.pop("applied_exit_revision", None)
    snap = _snapshot_session_owned_fields(before, _CLOSURE_SESSION_OWNED_KEYS)
    patch = _session_owned_field_patch(snap, after, _CLOSURE_SESSION_OWNED_KEYS, unset_removed=True)
    persist_real_session_patch(_SYM, _LIVE, patch, root=root)
    final = load_real_session(_SYM, _LIVE, root=root) or {}
    assert final.get("dynamic_exits_armed") is False
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_BASE, session=final)
    assert "combined_be" not in _overlay_kinds(overlays)