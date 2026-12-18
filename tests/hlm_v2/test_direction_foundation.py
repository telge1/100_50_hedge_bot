"""V2 direction foundation — mirrored LONG/SHORT vs legacy ``hlm_direction_config_v1``."""

from __future__ import annotations

import pytest

from hlm.core.direction import (
    DIRECTION_DOWN,
    DIRECTION_UP,
    HlmHedgeValidationError,
    LONG_PRIMARY_PROFILE,
    SHORT_PRIMARY_PROFILE,
    InvalidPrimaryDirection,
    PrimarySide,
    physical_leg_label,
    planned_close_rest_trigger_direction,
    planned_initial_hedge_open_trigger_direction,
    planned_partial_hedge_tp_trigger_direction,
    planned_rehedge_trigger_direction,
    profile_for_primary_side,
    profile_for_side,
    require_primary_side,
)


def test_long_primary_profile_fields() -> None:
    p = LONG_PRIMARY_PROFILE
    assert p.primary_position_idx == 1
    assert p.hedge_position_idx == 2
    assert p.primary_open_side == "Buy"
    assert p.hedge_open_side == "Sell"
    assert p.primary_close_side == "Sell"
    assert p.hedge_close_side == "Buy"


def test_short_primary_profile_fields() -> None:
    p = SHORT_PRIMARY_PROFILE
    assert p.primary_position_idx == 2
    assert p.hedge_position_idx == 1
    assert p.primary_open_side == "Sell"
    assert p.hedge_open_side == "Buy"
    assert p.primary_close_side == "Buy"
    assert p.hedge_close_side == "Sell"


def test_require_primary_side_invalid_message_matches_legacy_normalize() -> None:
    from research_charts.hlm_direction_config_v1 import normalize_primary_side

    with pytest.raises(HlmHedgeValidationError) as leg_exc:
        normalize_primary_side("sideways")
    with pytest.raises(InvalidPrimaryDirection) as v2_exc:
        require_primary_side("sideways")
    assert str(leg_exc.value) == str(v2_exc.value)


def test_require_primary_side_rejects_invalid() -> None:
    with pytest.raises(InvalidPrimaryDirection):
        require_primary_side(None)
    with pytest.raises(InvalidPrimaryDirection):
        require_primary_side("")
    with pytest.raises(InvalidPrimaryDirection):
        require_primary_side("diagonal")


def test_profile_for_side_explicit() -> None:
    assert profile_for_side("long") is LONG_PRIMARY_PROFILE
    assert profile_for_side("SHORT") is SHORT_PRIMARY_PROFILE
    assert profile_for_primary_side(PrimarySide.LONG) is LONG_PRIMARY_PROFILE


def test_trigger_mappings_long() -> None:
    p = LONG_PRIMARY_PROFILE
    assert planned_initial_hedge_open_trigger_direction(p) == DIRECTION_DOWN
    assert planned_rehedge_trigger_direction(p) == DIRECTION_DOWN
    assert planned_partial_hedge_tp_trigger_direction(p) == DIRECTION_DOWN
    assert planned_close_rest_trigger_direction(p) == DIRECTION_UP


def test_trigger_mappings_short() -> None:
    p = SHORT_PRIMARY_PROFILE
    assert planned_initial_hedge_open_trigger_direction(p) == DIRECTION_UP
    assert planned_rehedge_trigger_direction(p) == DIRECTION_UP
    assert planned_partial_hedge_tp_trigger_direction(p) == DIRECTION_UP
    assert planned_close_rest_trigger_direction(p) == DIRECTION_DOWN


def test_close_rest_explicit_override_not_offset_inversion() -> None:
    p = LONG_PRIMARY_PROFILE
    assert planned_close_rest_trigger_direction(p, explicit=DIRECTION_DOWN) == DIRECTION_DOWN
    assert planned_close_rest_trigger_direction(p) == DIRECTION_UP


def test_physical_leg_label() -> None:
    assert physical_leg_label(1) == "LONG"
    assert physical_leg_label(2) == "SHORT"
    assert physical_leg_label(9) == "IDX_9"


def test_mirrors_legacy_d24780d5_profiles_and_triggers() -> None:
    from research_charts.hlm_direction_config_v1 import (
        LONG_PRIMARY_DIRECTION,
        SHORT_PRIMARY_DIRECTION,
        direction_profile_for_side,
        planned_close_rest_trigger_direction as leg_close,
        planned_initial_hedge_open_trigger_direction as leg_hedge,
        planned_partial_hedge_tp_trigger_direction as leg_ptp,
        planned_rehedge_trigger_direction as leg_re,
    )

    for side, v2_prof, leg_prof in (
        ("long", LONG_PRIMARY_PROFILE, LONG_PRIMARY_DIRECTION),
        ("short", SHORT_PRIMARY_PROFILE, SHORT_PRIMARY_DIRECTION),
    ):
        assert v2_prof.name == leg_prof.name
        assert v2_prof.primary_position_idx == leg_prof.primary_position_idx
        assert v2_prof.hedge_position_idx == leg_prof.hedge_position_idx
        assert v2_prof.primary_open_side == leg_prof.primary_open_side
        assert v2_prof.hedge_open_side == leg_prof.hedge_open_side
        leg = direction_profile_for_side(side)
        assert leg_hedge(leg) == planned_initial_hedge_open_trigger_direction(v2_prof)
        assert leg_re(leg) == planned_rehedge_trigger_direction(v2_prof)
        assert leg_ptp(leg) == planned_partial_hedge_tp_trigger_direction(v2_prof)
        assert leg_close(leg) == planned_close_rest_trigger_direction(v2_prof)


@pytest.mark.parametrize(
    "doc,expected",
    [
        (None, "long"),
        ({}, "long"),
        ({"primary_side": "long"}, "long"),
        ({"primary_side": "SHORT"}, "short"),
        ({"strategy": {"primary_side": "short"}}, "short"),
        ({"primary_side": "", "strategy": {"primary_side": "long"}}, "long"),
        ({"bias": "LONG"}, "long"),
        ({"bias": "SHORT"}, "short"),
        ({"primary_side": "", "bias": "SHORT"}, "short"),
    ],
)
def test_session_primary_side_matches_legacy_preview(doc: dict | None, expected: str) -> None:
    from hlm.core.state_machine.session_primary_side import primary_side_from_session_doc
    from research_charts.hlm_direction_config_v1 import primary_side_from_preview

    assert primary_side_from_preview(doc) == expected
    assert primary_side_from_session_doc(doc) == expected


@pytest.mark.parametrize(
    "doc",
    [
        {"primary_side": "bogus"},
        {"strategy": {"primary_side": "sideways"}},
        {"primary_side": "", "strategy": {"primary_side": "nope"}},
    ],
)
def test_session_primary_side_invalid_explicit_raises(doc: dict) -> None:
    from hlm.core.state_machine.session_primary_side import primary_side_from_session_doc
    from research_charts.hlm_direction_config_v1 import primary_side_from_preview
    from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError as LegacyHlmHedgeValidationError

    with pytest.raises(LegacyHlmHedgeValidationError) as leg_exc:
        primary_side_from_preview(doc)
    with pytest.raises(HlmHedgeValidationError) as v2_exc:
        primary_side_from_session_doc(doc)
    assert isinstance(v2_exc.value, InvalidPrimaryDirection)
    assert isinstance(v2_exc.value, LegacyHlmHedgeValidationError)
    assert isinstance(leg_exc.value, LegacyHlmHedgeValidationError)
    assert v2_exc.value.code == "PRIMARY_DIRECTION_INVALID"
    assert str(leg_exc.value) == str(v2_exc.value)


def test_derive_main_state_invalid_primary_side_raises() -> None:
    from hlm.core.state_machine.snapshot_derive import derive_hlm_main_state

    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "parity-live",
        "real_session_active": True,
        "primary_side": "bogus",
        "accounting": {"long_qty": "0", "short_qty": "100"},
        "position_authority": {"long_state": "CONFIRMED_FLAT", "short_state": "CONFIRMED_ACTIVE"},
    }
    with pytest.raises(HlmHedgeValidationError):
        derive_hlm_main_state(doc)


def test_mirrors_legacy_ws_physical_indexes() -> None:
    from research_charts.hlm_direction_ws_contract_v1 import (
        LONG_PRIMARY_WS,
        SHORT_PRIMARY_WS,
    )

    assert LONG_PRIMARY_PROFILE.primary_position_idx == LONG_PRIMARY_WS.primary_position_idx
    assert LONG_PRIMARY_PROFILE.hedge_position_idx == LONG_PRIMARY_WS.hedge_position_idx
    assert SHORT_PRIMARY_PROFILE.primary_position_idx == SHORT_PRIMARY_WS.primary_position_idx
    assert SHORT_PRIMARY_PROFILE.hedge_position_idx == SHORT_PRIMARY_WS.hedge_position_idx