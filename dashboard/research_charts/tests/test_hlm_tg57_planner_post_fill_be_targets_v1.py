"""TG57 — planner BE targets after fill override clear (blocking QA scenario)."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from research_charts.hlm_live_real_be_exit_overlay_v1 import append_real_be_exit_overlays, confirmed_exit_price
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    bind_manual_override_meta,
    build_real_exit_levels,
    clear_manual_overrides_on_confirmed_fill,
    exit_targets_from_plan,
    plan_real_dynamic_exit_sync,
)
from research_charts.hlm_live_real_exit_status_v1 import enrich_real_exit_status_fields
from research_charts.hlm_live_real_exit_leg_v1 import merge_exit_leg_into_store
from research_charts.hlm_live_real_store_v1 import load_real_session, mutate_real_session, save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import _persist_ws_ingest_session_delta
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_setup_ledger_v1 import replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_SL = setup_order_link_id(_BASE, "short-sl", generation=1)
_TP = setup_order_link_id(_BASE, "long-tp", generation=1)
_BE_NEW = "0.04890"
_LT_OLD = "0.04951"
_SL_OLD = "0.04955"


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    from hlm.strategy.break_even import CombinedBreakEvenResult

    def _be_04890(acct, snapshot, *, calculated_at: str):
        return CombinedBreakEvenResult(
            price=Decimal(_BE_NEW),
            calculation_status="ok",
            accounting_status="ok",
            calculation_revision="tg57-qa-scenario",
            calculated_at=calculated_at,
            fees_paid=Decimal("0"),
            fees_exit_at_be=Decimal("0"),
            realized_gross_pnl=Decimal("0"),
            funding_net=Decimal("0"),
            net_pnl_at_be=Decimal("0"),
            net_pnl_at_mark=None,
            reason=None,
        )

    monkeypatch.setattr("research_charts.hlm_live_real_exit_lifecycle_v1.compute_combined_be", _be_04890)
    monkeypatch.setattr("research_charts.hlm_exit_sync_v1.compute_combined_be", _be_04890)
    import research_charts.hlm_setup_registry_v1 as reg
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    reg._registry_path().write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    yield


def _leg(name: str, px: str) -> dict:
    return {
        "leg": name,
        "confirmed_price": px,
        "exchange_confirmed_price": px,
        "requested_normalized_price": px,
        "confirmation_status": "exchange_confirmed",
        "order_id": "tp-oid" if name == "long_tp" else "sl-oid",
        "native_order_bound": True,
    }


def _session_doc(*, overrides: dict | None = None) -> dict:
    legs = {"long_tp": _leg("long_tp", _LT_OLD), "short_sl": _leg("short_sl", _SL_OLD)}
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 59,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "manual_exit_overrides": dict(overrides or {"long_tp": _LT_OLD, "short_sl": _SL_OLD}),
        "manual_exit_override_meta": {},
        "exit_legs": legs,
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "long_qty": "1000",
            "short_qty": "500",
            "long_avg": "0.04900",
            "short_avg": "0.04910",
            "fees_paid": "0",
            "realized_gross_pnl": "0",
            "funding_net": "0",
            "ledger_revision": "1",
            "position_revision": "pos-1",
        },
        "hedge_lifecycle_p1hfg": {"hedge_cum_filled_qty": "500"},
    }


def _ledger():
    from research_charts.hlm_simulation_accounting_v1 import fixture_doge_ref_a

    return replay_ledger(fixture_doge_ref_a(setup_id=_BASE), hedge_setup_id=_BASE, symbol=_SYM, data_source="TEST")


def _ws_row(ms: int) -> dict:
    return {
        "symbol": _SYM,
        "ownership": "owned",
        "observation": {
            "symbol": _SYM,
            "order_id": "sl-oid",
            "order_link_id": _SL,
            "order_status": "Untriggered",
            "trigger_price": _SL_OLD,
            "updated_time_ms": ms,
        },
        "session_patch": {"ok": True},
        "native_exit_bind": {"bound": False},
    }


def test_planner_be_targets_after_fill_override_clear(env):
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = resolve_real_exec_dir()
    doc = _session_doc()
    save_real_session(doc, root=root)

    levels_with_ovr = build_real_exit_levels(session_doc=doc, preview={}, setup_id=_LIVE, symbol=_SYM)
    assert levels_with_ovr.get("long_tp_price") == _LT_OLD

    def _clear_on_fill(d: dict) -> None:
        clear_manual_overrides_on_confirmed_fill(d, applied_execution_ids=["fill-post-drags"])

    mutate_real_session(_SYM, _LIVE, _clear_on_fill, root=root)
    cleared = load_real_session(_SYM, _LIVE, root=root) or {}
    assert not cleared.get("manual_exit_overrides")
    assert confirmed_exit_price(cleared, "long_tp") == _LT_OLD
    assert confirmed_exit_price(cleared, "short_sl") == _SL_OLD

    levels_cleared = build_real_exit_levels(session_doc=cleared, preview={}, setup_id=_LIVE, symbol=_SYM)
    assert levels_cleared.get("long_tp_price") is None
    assert levels_cleared.get("short_sl_price") is None

    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_LIVE,
        session_doc=cleared,
        preview={"strategy": {}},
        ledger=_ledger(),
        position_snapshot=None,
        existing_legs=cleared.get("exit_legs") or {},
    )
    assert prep.get("ok") is not False
    sync_plan = prep.get("sync_plan") or {}
    exit_lv = prep.get("exit_levels") or {}
    targets = exit_targets_from_plan(sync_plan, exit_lv)
    plan_lt = sync_plan.get("long_tp_price")
    plan_sl = sync_plan.get("short_sl_price")
    math_be = str((sync_plan.get("combined_be") or {}).get("price") or "")
    assert math_be == _BE_NEW
    assert plan_lt == plan_sl == "0.04891", f"sync_plan targets (tradeable tick): {plan_lt}/{plan_sl}"
    for leg in ("long_tp", "short_sl"):
        tgt = targets.get(leg)
        assert tgt not in (_LT_OLD, _SL_OLD), f"{leg} must not plan from stale override/confirmed mirror"
    assert targets.get("long_tp") == targets.get("short_sl") == plan_lt

    chart_lt, chart_sl = _chart_prices(cleared)
    panel = enrich_real_exit_status_fields({}, symbol=_SYM, setup_id=_LIVE, session=cleared)
    assert panel["exit_levels"]["long_tp_price"] == _LT_OLD
    assert panel["exit_levels"]["short_sl_price"] == _SL_OLD

    def confirm_be(d: dict) -> None:
        legs = dict(d.get("exit_legs") or {})
        merge_exit_leg_into_store(legs, "long_tp", _leg("long_tp", _BE_NEW))
        merge_exit_leg_into_store(legs, "short_sl", _leg("short_sl", _BE_NEW))
        d["exit_legs"] = legs

    mutate_real_session(_SYM, _LIVE, confirm_be, root=root)
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    panel2 = enrich_real_exit_status_fields({}, symbol=_SYM, setup_id=_LIVE, session=after)
    assert panel2["exit_levels"]["long_tp_price"] == _BE_NEW
    assert panel2["exit_levels"]["short_sl_price"] == _BE_NEW

    mutate_real_session(_SYM, _LIVE, lambda d: bind_manual_override_meta(d, leg="short_sl", price="0.04910"), root=root)
    for i in range(100):
        _persist_ws_ingest_session_delta(_SYM, _LIVE, [_ws_row(5000 + i)])
    final = load_real_session(_SYM, _LIVE, root=root) or {}
    assert final["manual_exit_overrides"]["short_sl"] == "0.04910"
    assert confirmed_exit_price(final, "short_sl") == "0.04910"
    assert confirmed_exit_price(final, "long_tp") == _BE_NEW


def _chart_prices(doc: dict) -> tuple[str | None, str | None]:
    overlays = append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=doc)
    out: dict[str, str] = {}
    for o in overlays:
        k = (o.get("metadata") or {}).get("hlm_exit_kind")
        if k in ("long_tp", "short_sl"):
            out[k] = str(o.get("price"))
    return out.get("long_tp"), out.get("short_sl")


def test_short_primary_manual_overrides_preserved_in_exit_levels(env):
    """SHORT-primary dynamic exit levels honor confirmed manual prices (TG57 pattern)."""
    from research_charts.hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    session = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "primary_side": "short",
        "dynamic_exits_armed": True,
        "manual_exit_overrides": {"short_tp": "0.04900", "long_sl": "0.04880"},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "long_qty": "250",
            "short_qty": "500",
            "ledger_revision": "tg57-short",
            "position_revision": "tg57-short-pos",
        },
        "exit_legs": {
            "short_tp": _leg("short_tp", "0.04900"),
            "long_sl": _leg("long_sl", "0.04880"),
        },
    }
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState

    ledger = HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("250"),
        long_avg=Decimal("0.04842"),
        short_qty=Decimal("500"),
        short_avg=Decimal("0.04842"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.02"),
        funding_net=Decimal("0"),
        fill_count=9,
        ledger_revision="tg57-short",
        data_source="WORKER",
        accounting_status="ok",
    )
    prep = plan_real_dynamic_exit_sync(
        symbol=_SYM,
        setup_id=_BASE,
        session_doc=session,
        preview={"strategy": {"primary_side": "short"}},
        ledger=ledger,
        position_snapshot=None,
        existing_legs=session["exit_legs"],
    )
    profile = direction_profile_for_real(session, {"strategy": {"primary_side": "short"}})
    assert profile.is_short_primary()
    assert prep["exit_levels"].get("short_tp_price") == "0.04900"
    assert prep["exit_levels"].get("long_sl_price") == "0.04880"