"""Unified direction: WS adapter consumes DirectionProfile; readiness stays strategy-free."""

from __future__ import annotations

import pytest

from research_charts.hlm_direction_ws_contract_v1 import (
    LONG_PRIMARY_WS,
    PHYSICAL_LONG_POSITION_IDX,
    PHYSICAL_SHORT_POSITION_IDX,
    SHORT_PRIMARY_WS,
    readiness_must_ignore_strategy_fields,
    resolve_direction_ws_contract,
)
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError


def test_physical_indices_unchanged():
    assert PHYSICAL_LONG_POSITION_IDX == 1
    assert PHYSICAL_SHORT_POSITION_IDX == 2
    assert LONG_PRIMARY_WS.primary_position_idx == 1
    assert LONG_PRIMARY_WS.hedge_position_idx == 2
    assert SHORT_PRIMARY_WS.primary_position_idx == 2
    assert SHORT_PRIMARY_WS.hedge_position_idx == 1


def test_legacy_session_without_direction_metadata_is_long_primary():
    assert resolve_direction_ws_contract({}).name == "long_primary"
    assert resolve_direction_ws_contract({"trade_generation": 18}).name == "long_primary"


def test_explicit_short_primary_side_is_not_interpreted_as_long():
    contract = resolve_direction_ws_contract({"primary_side": "short", "live_setup_id": "x-live"})
    assert contract is SHORT_PRIMARY_WS


def test_conflicting_direction_fields_fail_closed():
    with pytest.raises(HlmHedgeValidationError):
        resolve_direction_ws_contract({"primary_side": "short", "direction": "LONG"})


def test_readiness_snapshot_must_ignore_strategy_fields():
    snap = {
        "connected": True,
        "authenticated": True,
        "heartbeat_ok": True,
        "exchange_synced": True,
        "overall": "READY",
    }
    assert readiness_must_ignore_strategy_fields(snap) is True
    assert readiness_must_ignore_strategy_fields({**snap, "primary_side": "short"}) is False
