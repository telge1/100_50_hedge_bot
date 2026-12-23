"""SHORT P1A — initial SHORT TP chart resolution, preview, exit-state (mock; no orders)."""

from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_direction_config_v1 import (
    apply_direction_metadata_to_preview,
    canonical_direction_profile,
    initial_tp_mapping_for_primary_side,
    initial_tp_mapping_for_preview,
)
from research_charts.hlm_exit_phase_v1 import (
    clear_initial_short_tp_exit_state,
    persist_initial_short_tp,
    realign_exit_state_for_automatic_clean_start,
    reset_exit_state_for_automatic_clean_start,
)
from research_charts.hlm_exit_state_v1 import load_exit_state
from research_charts.hlm_hedge_schema_v1 import HEDGE_ACTIONS, build_hedge_metadata
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, clear_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_initial_long_tp_authority_v1 import (
    _initial_tp_chart_setup_filter,
    apply_authoritative_initial_long_tp_to_preview,
    apply_authoritative_initial_short_tp_to_preview,
    resolve_initial_long_tp_from_chart,
    resolve_initial_short_tp_from_chart,
    session_doc_dynamic_armed,
)
from research_charts.hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP
from research_charts.hlm_setup_lane_v1 import live_chart_setup_id, sim_chart_setup_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_setup_registry_v1 import get_or_create_setup_id
from research_charts.workspace_session import reset_workspace_for_tests
from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE

_SYM = "DOGEUSDT"
_TP_SHORT = "0.04500"
_TP_LONG = "0.04800"
_REPO = Path(__file__).resolve().parents[4]
_DOGE = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p1a_env(monkeypatch, tmp_path):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "p1a")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv(
        "POOLS_OB_DELTA_BOT_ROOT",
        os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(_REPO / "pools+ob+delta_bot")),
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    ws = reset_workspace_for_tests()
    setup = get_or_create_setup_id(_SYM)
    return ws, setup


def _hline(ws, setup: str, price: str, action: str, *, direction: str = "down"):
    drow = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(drow)
    assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=action, trigger_direction=direction)
    return drow


def _hline_stamped_only(ws, setup: str, price: str, action: str, *, direction: str = "down"):
    """Stamp hedge metadata without assign-side duplicate clearing (ambiguity tests)."""
    from dataclasses import replace

    drow = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    meta = build_hedge_metadata(
        hedge_setup_id=sim_chart_setup_id(setup),
        hedge_action=action,
        trigger_direction=direction,
    )
    stamped = ws._trp["dc_replace"](drow, metadata=meta, style=drow.style)
    ws.drawings.add_drawing(stamped)
    return stamped


def _short_preview(setup: str, **strategy) -> dict:
    p = {
        "symbol": _SYM,
        "hedge_setup_id": setup,
        "strategy": {"primary_side": "short", **strategy},
    }
    apply_direction_metadata_to_preview(p, "short")
    return p


# --- Direction profile canonical mapping ---


def test_canonical_initial_tp_mapping_long_short():
    long_m = initial_tp_mapping_for_primary_side("long")
    short_m = initial_tp_mapping_for_primary_side("short")
    assert long_m == {
        "hedge_action": "initial_long_tp",
        "strategy_price_key": "initial_long_tp_price",
        "exit_leg_key": "long_tp",
        "position_idx": 1,
    }
    assert short_m == {
        "hedge_action": "initial_short_tp",
        "strategy_price_key": "initial_short_tp_price",
        "exit_leg_key": "short_tp",
        "position_idx": 2,
    }
    assert canonical_direction_profile("long").initial_tp_exit_leg_key == "long_tp"
    assert canonical_direction_profile("short").primary_position_idx == 2


def test_hedge_schema_includes_initial_short_tp():
    assert "initial_short_tp" in HEDGE_ACTIONS
    assert (
        initial_tp_mapping_for_preview(_short_preview("hlm-dogeusdt-test"))["hedge_action"]
        == "initial_short_tp"
    )


# --- Chart resolution ---


def test_short_no_initial_tp_line_on_chart(p1a_env):
    ws, setup = p1a_env
    preview = _short_preview(setup)
    out = resolve_initial_short_tp_from_chart(ws, symbol=_SYM, hedge_setup_id=setup)
    assert out.get("ok") is True
    assert out.get("price") is None
    apply = apply_authoritative_initial_short_tp_to_preview(
        ws, preview, symbol=_SYM, persist_exit_state=False
    )
    assert apply.get("skipped") == "no_initial_short_tp_on_chart"


def test_short_unique_initial_tp_line_resolves(p1a_env):
    ws, setup = p1a_env
    _hline(ws, setup, _TP_SHORT, "initial_short_tp", direction="down")
    out = resolve_initial_short_tp_from_chart(ws, symbol=_SYM, hedge_setup_id=setup)
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    assert Decimal(str(out.get("price"))) == round_trade_price(_SYM, Decimal(_TP_SHORT))


def test_short_ambiguous_initial_tp_lines_fail(p1a_env):
    ws, setup = p1a_env
    _hline_stamped_only(ws, setup, "0.04400", "initial_short_tp", direction="down")
    _hline_stamped_only(ws, setup, "0.04600", "initial_short_tp", direction="down")
    out = resolve_initial_short_tp_from_chart(ws, symbol=_SYM, hedge_setup_id=setup)
    assert out.get("ok") is False
    assert "ambiguous" in str(out.get("error"))


# --- Preview + exit-state ---


def test_short_preview_and_exit_state_persist_without_long_fields(p1a_env):
    ws, setup = p1a_env
    _hline(ws, setup, _TP_SHORT, "initial_short_tp", direction="down")
    preview = _short_preview(setup)
    out = apply_authoritative_initial_short_tp_to_preview(
        ws, preview, symbol=_SYM, persist_exit_state=True
    )
    assert out.get("ok") is True
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    want = round_trade_price(_SYM, Decimal(_TP_SHORT))
    assert Decimal(str(preview["strategy"]["initial_short_tp_price"])) == want
    assert "initial_long_tp_price" not in preview["strategy"]
    state = load_exit_state(setup, symbol=_SYM)
    assert state is not None
    assert state.initial_short_tp_price == want
    assert state.short_tp_price == want
    assert state.initial_long_tp_price is None


def test_long_wrapper_unchanged_does_not_set_short_price(p1a_env):
    ws, setup = p1a_env
    _hline(ws, setup, _TP_LONG, "initial_long_tp", direction="up")
    preview = {
        "symbol": _SYM,
        "hedge_setup_id": setup,
        "strategy": {"primary_side": "long"},
    }
    apply_authoritative_initial_long_tp_to_preview(ws, preview, symbol=_SYM, persist_exit_state=True)
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    want_long = round_trade_price(_SYM, Decimal(_TP_LONG))
    assert Decimal(str(preview["strategy"]["initial_long_tp_price"])) == want_long
    assert "initial_short_tp_price" not in preview["strategy"]
    state = load_exit_state(setup, symbol=_SYM)
    assert state.initial_long_tp_price == want_long
    assert state.initial_short_tp_price is None


def test_short_reset_and_realign(p1a_env):
    _ws, setup = p1a_env
    preview = _short_preview(
        setup,
        exit_phase="initial",
        initial_short_tp_price=_TP_SHORT,
    )
    assert realign_exit_state_for_automatic_clean_start(
        hedge_setup_id=setup, symbol=_SYM, strategy=preview["strategy"]
    )
    state = load_exit_state(setup, symbol=_SYM)
    assert state.initial_short_tp_price == Decimal(_TP_SHORT)
    state = load_exit_state(setup, symbol=_SYM)
    from research_charts.hlm_exit_state_v1 import save_exit_state
    from research_charts.hlm_exit_state_v1 import HlmExitLevelState

    armed = HlmExitLevelState(
        hedge_setup_id=setup,
        symbol=_SYM,
        long_tp_price=None,
        short_sl_price=None,
        applied_revision=None,
        initial_long_tp_price=None,
        short_tp_price=Decimal(_TP_SHORT),
        initial_short_tp_price=Decimal(_TP_SHORT),
        dynamic_exits_armed=True,
        setup_completed=False,
    )
    save_exit_state(armed)
    assert reset_exit_state_for_automatic_clean_start(
        hedge_setup_id=setup, symbol=_SYM, strategy=preview["strategy"]
    )
    refreshed = load_exit_state(setup, symbol=_SYM)
    assert refreshed is not None
    assert refreshed.dynamic_exits_armed is False
    assert refreshed.initial_short_tp_price == Decimal(_TP_SHORT)


def test_short_line_clear_clears_exit_state(p1a_env):
    ws, setup = p1a_env
    preview = _short_preview(setup)
    apply_authoritative_initial_short_tp_to_preview(
        ws, preview, symbol=_SYM, persist_exit_state=True
    )
    persist_initial_short_tp(hedge_setup_id=setup, symbol=_SYM, price=Decimal(_TP_SHORT))
    assert load_exit_state(setup, symbol=_SYM) is not None
    clear_initial_short_tp_exit_state(hedge_setup_id=setup, symbol=_SYM)
    assert load_exit_state(setup, symbol=_SYM) is None


def test_dynamic_armed_skips_short_initial_tp_apply(p1a_env):
    ws, setup = p1a_env
    _hline(ws, setup, _TP_SHORT, "initial_short_tp", direction="down")
    preview = _short_preview(setup, dynamic_exits_armed=True)
    preview["dynamic_exits_armed"] = True
    out = apply_authoritative_initial_short_tp_to_preview(ws, preview, symbol=_SYM)
    assert out.get("skipped") == "dynamic_exits_armed"
    assert session_doc_dynamic_armed(preview, profile=SHORT_PRIMARY_PROFILE)


def test_long_profile_dynamic_armed_unchanged(p1a_env):
    preview = {"strategy": {"exit_phase": "dynamic"}, "dynamic_exits_armed": True}
    assert session_doc_dynamic_armed(preview, profile=LONG_PRIMARY_PROFILE)


# --- Setup-lane correction (synthetic; no extra session load) ---


def _live_hline_stamped(ws, setup: str, price: str, action: str):
    live_setup = live_chart_setup_id(setup)
    drow = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
    meta = build_hedge_metadata(
        hedge_setup_id=live_setup,
        hedge_action=action,
        trigger_direction="up" if action == "initial_long_tp" else "down",
    )
    meta["owner"] = HLM_LIVE_PREVIEW_OWNERSHIP
    meta["ownership"] = HLM_LIVE_PREVIEW_OWNERSHIP
    stamped = ws._trp["dc_replace"](drow, metadata=meta, style=drow.style)
    ws.drawings.add_drawing(stamped)
    return stamped


def test_setup_filter_no_session_load_when_session_doc_supplied(monkeypatch, p1a_env):
    _ws, setup = p1a_env
    live_calls = {"n": 0}

    def _spy(preview, symbol):
        live_calls["n"] += 1
        return {"real_session_active": True}

    import research_charts.hlm_live_preview_sync_v1 as ps

    monkeypatch.setattr(ps, "_load_real_session_doc_for_preview", _spy)
    preview = {"symbol": _SYM, "live_setup_id": f"{setup}-live", "hedge_setup_id": setup}
    _initial_tp_chart_setup_filter(
        setup,
        symbol=_SYM,
        preview=preview,
        session_doc={"real_session_active": True},
    )
    assert live_calls["n"] == 0


def test_setup_filter_active_session_without_preview_uses_live_lane(p1a_env):
    ws, setup = p1a_env
    _hline(ws, setup, _TP_LONG, "initial_long_tp", direction="up")
    _live_hline_stamped(ws, setup, "0.04900", "initial_long_tp")
    sess = {"real_session_active": True}
    out = resolve_initial_long_tp_from_chart(
        ws, symbol=_SYM, hedge_setup_id=setup, preview=None, session_doc=sess
    )
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    assert Decimal(str(out.get("price"))) == round_trade_price(_SYM, Decimal("0.04900"))


def test_setup_filter_dual_lanes_prefers_live_with_active_session(p1a_env):
    ws, setup = p1a_env
    _hline(ws, setup, _TP_LONG, "initial_long_tp", direction="up")
    _live_hline_stamped(ws, setup, "0.04950", "initial_long_tp")
    sess = {"real_session_active": True}
    out = resolve_initial_long_tp_from_chart(
        ws, symbol=_SYM, hedge_setup_id=setup, preview=None, session_doc=sess
    )
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    assert Decimal(str(out.get("price"))) == round_trade_price(_SYM, Decimal("0.04950"))


def test_setup_filter_active_session_empty_preview_live_lane(p1a_env):
    ws, setup = p1a_env
    _live_hline_stamped(ws, setup, "0.04920", "initial_long_tp")
    preview = {"symbol": _SYM, "hedge_setup_id": setup, "strategy": {"primary_side": "long"}}
    sess = {"real_session_active": True}
    filt = _initial_tp_chart_setup_filter(
        setup, symbol=_SYM, preview=preview, session_doc=sess
    )
    assert filt == live_chart_setup_id(setup)
    out = resolve_initial_long_tp_from_chart(
        ws, symbol=_SYM, hedge_setup_id=setup, preview=preview, session_doc=sess
    )
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    assert Decimal(str(out.get("price"))) == round_trade_price(_SYM, Decimal("0.04920"))


def test_setup_filter_inactive_session_with_context_matches_baseline_live(p1a_env):
    ws, setup = p1a_env
    _live_hline_stamped(ws, setup, "0.04930", "initial_long_tp")
    sess = {"real_session_active": False}
    filt = _initial_tp_chart_setup_filter(
        setup, symbol=_SYM, preview=None, session_doc=sess
    )
    assert filt == live_chart_setup_id(setup)


def test_short_real_context_selects_live_short_tp(p1a_env):
    ws, setup = p1a_env
    _hline(ws, setup, _TP_SHORT, "initial_short_tp", direction="down")
    _live_hline_stamped(ws, setup, "0.04400", "initial_short_tp")
    sess = {"real_session_active": True}
    preview = {"symbol": _SYM, "hedge_setup_id": setup, "live_setup_id": f"{setup}-live"}
    out = resolve_initial_short_tp_from_chart(
        ws, symbol=_SYM, hedge_setup_id=setup, preview=preview, session_doc=sess
    )
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    assert Decimal(str(out.get("price"))) == round_trade_price(_SYM, Decimal("0.04400"))


def test_short_sim_without_real_context_uses_sim_lane(p1a_env):
    ws, setup = p1a_env
    _hline(ws, setup, _TP_SHORT, "initial_short_tp", direction="down")
    filt = _initial_tp_chart_setup_filter(setup, symbol=_SYM, preview=None, session_doc=None)
    assert filt == sim_chart_setup_id(setup)
    out = resolve_initial_short_tp_from_chart(ws, symbol=_SYM, hedge_setup_id=setup)
    from research_charts.hlm_instrument_precision_v1 import round_trade_price

    assert Decimal(str(out.get("price"))) == round_trade_price(_SYM, Decimal(_TP_SHORT))