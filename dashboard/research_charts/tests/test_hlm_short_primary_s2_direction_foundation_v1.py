"""S2 — direction metadata foundation (SHORT blocked, LONG unchanged)."""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_direction_config_v1 import (
    LONG_PRIMARY_DIRECTION,
    PRIMARY_DIRECTION_CONFLICT,
    PRIMARY_DIRECTION_IMMUTABLE,
    PRIMARY_DIRECTION_INVALID,
    SHORT_PRIMARY_DIRECTION,
    SHORT_PRIMARY_NOT_IMPLEMENTED,
    apply_direction_metadata_to_preview,
    direction_profile_for_side,
    normalize_primary_side,
    parse_requested_primary_side,
    planned_close_rest_trigger_direction,
    planned_initial_hedge_open_trigger_direction,
    planned_partial_hedge_tp_trigger_direction,
    planned_rehedge_trigger_direction,
    planned_primary_qty_from_strategy,
    primary_side_from_preview,
)
from research_charts.hlm_position_authority_contract_v1 import resolve_primary_position_for_hedge_tick
from research_charts.hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP, HlmHedgeValidationError
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_service_v1 import live_prepare, live_start, validate_preview_doc
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_REPO = Path(__file__).resolve().parents[4]


@pytest.fixture
def s2_env(monkeypatch, tmp_path):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "s2")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv(
        "POOLS_OB_DELTA_BOT_ROOT",
        os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(_REPO / "pools+ob+delta_bot")),
    )
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    for act, px, d in (("hedge_open_50", 0.09, "down"), ("hedge_close_25", 0.11, "up")):
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws, paths


def _prep(ws, **extra):
    body = {"symbol": "DOGEUSDT", "planned_long_qty": "100", "readiness_variant": "B", **extra}
    return live_prepare(ws, body)


# --- A. Direction configuration ---


def test_direction_default_legacy_long():
    side, errs = parse_requested_primary_side({})
    assert side == "long"
    assert errs == []
    assert direction_profile_for_side(side).primary_position_idx == 1
    assert direction_profile_for_side(side).hedge_position_idx == 2


def test_direction_explicit_long_and_short_profiles():
    long_p = direction_profile_for_side("long")
    short_p = direction_profile_for_side("short")
    assert long_p.primary_open_side == "Buy" and long_p.hedge_open_side == "Sell"
    assert short_p.primary_open_side == "Sell" and short_p.hedge_open_side == "Buy"
    assert short_p.primary_position_idx == 2 and short_p.hedge_position_idx == 1


def test_direction_invalid_rejected():
    with pytest.raises(HlmHedgeValidationError):
        normalize_primary_side("sideways")
    _, errs = parse_requested_primary_side({"primary_side": "bogus"})
    assert any(e.startswith(PRIMARY_DIRECTION_INVALID) for e in errs)


def test_direction_conflicting_request_rejected():
    _, errs = parse_requested_primary_side({"primary_side": "long", "trade_direction": "short"})
    assert PRIMARY_DIRECTION_CONFLICT in errs


def test_direction_trigger_helpers():
    assert planned_initial_hedge_open_trigger_direction(LONG_PRIMARY_DIRECTION) == DIRECTION_DOWN
    assert planned_initial_hedge_open_trigger_direction(SHORT_PRIMARY_DIRECTION) == DIRECTION_UP
    assert planned_partial_hedge_tp_trigger_direction(LONG_PRIMARY_DIRECTION) == DIRECTION_DOWN
    assert planned_partial_hedge_tp_trigger_direction(SHORT_PRIMARY_DIRECTION) == DIRECTION_UP
    assert planned_rehedge_trigger_direction(LONG_PRIMARY_DIRECTION) == DIRECTION_DOWN
    assert planned_rehedge_trigger_direction(SHORT_PRIMARY_DIRECTION) == DIRECTION_UP
    assert planned_close_rest_trigger_direction(LONG_PRIMARY_DIRECTION) == DIRECTION_UP
    assert planned_close_rest_trigger_direction(SHORT_PRIMARY_DIRECTION) == DIRECTION_DOWN


# --- B. Persistence ---


def test_legacy_session_deserialization_defaults_long(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "legacy")
    legacy = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-legacy-live",
        "trade_generation": 3,
        "strategy": {"planned_long_qty": "50"},
        "data_source": "HLM_LIVE_REAL",
    }
    save_real_session(legacy, root=paths["real_exec"])
    loaded = load_real_session("DOGEUSDT", "hlm-dogeusdt-legacy-live", root=paths["real_exec"])
    assert loaded is not None
    assert loaded["primary_side"] == "long"
    assert loaded["trade_generation"] == 3


def test_short_metadata_preview_persists(s2_env):
    ws, paths = s2_env
    out = _prep(ws, primary_side="short")
    prev = out["preview"]
    from research_charts.hlm_live_store_v1 import preview_path

    save_preview(prev, root=paths["preview"])
    disk = json.loads(preview_path("DOGEUSDT", prev["live_setup_id"], root=paths["preview"]).read_text())
    assert disk["primary_side"] == "short"
    assert disk["bias"] == "SHORT"
    assert out["validation"]["ready_for_start"] is False


# --- C. Direction immutability ---


def test_direction_immutable_after_prepare(s2_env):
    ws, _ = s2_env
    first = _prep(ws, primary_side="long")
    with pytest.raises(HlmHedgeValidationError) as exc:
        _prep(ws, primary_side="short")
    assert PRIMARY_DIRECTION_IMMUTABLE in str(exc.value)


def test_direction_immutable_during_pending_entry(s2_env, monkeypatch):
    ws, paths = s2_env
    prep = _prep(ws, primary_side="long")
    sid = prep["preview"]["live_setup_id"]
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "entry_submit_status": "SUBMITTED",
            "primary_side": "long",
        },
        root=paths["real_exec"],
    )
    preview = prep["preview"]
    from research_charts.hlm_direction_config_v1 import direction_change_forbidden

    assert (
        direction_change_forbidden(
            preview,
            {"primary_side": "short"},
            session_doc=load_real_session("DOGEUSDT", sid, root=paths["real_exec"]),
        )
        == PRIMARY_DIRECTION_IMMUTABLE
    )


# --- D. SHORT execution safety ---


def test_short_cannot_start_via_api(s2_env, monkeypatch):
    ws, _ = s2_env
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    prep = _prep(ws, primary_side="short", force_refresh=True)
    sid = prep["preview"]["live_setup_id"]
    before = load_real_session("DOGEUSDT", sid) or {}
    gen_before = before.get("trade_generation")
    blocked = live_start(
        {
            "symbol": "DOGEUSDT",
            "hedge_setup_id": sid,
            "user_confirmed_real_start": True,
            "primary_side": "short",
        }
    )
    assert blocked.get("reason") == SHORT_PRIMARY_NOT_IMPLEMENTED
    assert int(blocked.get("actual_exchange_writes") or 0) == 0
    after = load_real_session("DOGEUSDT", sid) or {}
    assert after.get("trade_generation") == gen_before


def test_short_ready_for_start_false(s2_env):
    ws, _ = s2_env
    val = _prep(ws, primary_side="short")["validation"]
    assert SHORT_PRIMARY_NOT_IMPLEMENTED in val.get("exchange_blockers", [])
    assert val["ready_for_start"] is False


# --- E. LONG functional equivalence ---


def test_long_prepare_equivalent_with_explicit_primary_side(s2_env):
    ws, _ = s2_env
    legacy = _prep(ws, force_refresh=True)
    explicit = _prep(ws, primary_side="long", force_refresh=True)
    for key in ("order_plan", "strategy"):
        assert legacy["preview"][key] == explicit["preview"][key]
    assert explicit["preview"]["primary_side"] == "long"
    assert legacy["validation"]["ready_for_start"] == explicit["validation"]["ready_for_start"]


def test_planned_primary_qty_accessor_does_not_change_long(s2_env):
    ws, _ = s2_env
    strat = _prep(ws)["preview"]["strategy"]
    assert planned_primary_qty_from_strategy(strat) == strat["planned_long_qty"]


def test_short_position_authority_fails_closed():
    out = resolve_primary_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc={"live_setup_id": "x"},
        preview={"primary_side": "short", "bias": "SHORT"},
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=None,
        primary_side="short",
    )
    assert out.get("authorized_for_hedge_execution") is False
    assert out.get("state") != "CONFIRMED_SHORT_ACTIVE"