"""Mirrored LONG / SHORT line contracts (trigger direction only — prices stay operator-owned)."""

from __future__ import annotations

from hlm.core.direction.profile import (
    DirectionProfile,
    planned_close_rest_trigger_direction,
    planned_initial_hedge_open_trigger_direction,
    planned_partial_hedge_tp_trigger_direction,
    planned_rehedge_trigger_direction,
)

from .constants import (
    CALCULATED_LINE_IDENTIFIERS,
    HEDGE_ACTION_BY_KIND,
    HEDGE_ACTION_PRIMARY_ENTRY,
    OPERATOR_EDITABLE_HEDGE_ACTIONS,
    ChartLineKind,
)
from .models import LineContractSpec


def mirrored_line_contracts(profile: DirectionProfile) -> tuple[LineContractSpec, ...]:
    hedge_dir = planned_initial_hedge_open_trigger_direction(profile)
    tp_dir = planned_partial_hedge_tp_trigger_direction(profile)
    re_dir = planned_rehedge_trigger_direction(profile)
    cr_dir = planned_close_rest_trigger_direction(profile)
    specs: list[LineContractSpec] = [
        LineContractSpec(
            kind=ChartLineKind.PRIMARY_ENTRY,
            hedge_action=HEDGE_ACTION_PRIMARY_ENTRY,
            trigger_direction="limit",
            operator_editable=True,
            price_authority="strategy.limit_price",
        ),
        LineContractSpec(
            kind=ChartLineKind.INITIAL_TP,
            hedge_action=profile.initial_tp_hedge_action,
            trigger_direction="calculated",
            operator_editable=False,
            price_authority=f"strategy.{profile.initial_tp_strategy_price_key}",
        ),
        LineContractSpec(
            kind=ChartLineKind.HEDGE_OPEN,
            hedge_action=HEDGE_ACTION_BY_KIND[ChartLineKind.HEDGE_OPEN],
            trigger_direction=hedge_dir,
            operator_editable=True,
            price_authority="trigger_price_raw",
        ),
        LineContractSpec(
            kind=ChartLineKind.PARTIAL_TP,
            hedge_action=HEDGE_ACTION_BY_KIND[ChartLineKind.PARTIAL_TP],
            trigger_direction=tp_dir,
            operator_editable=True,
            price_authority="trigger_price_raw",
        ),
        LineContractSpec(
            kind=ChartLineKind.RE_HEDGE,
            hedge_action=HEDGE_ACTION_BY_KIND[ChartLineKind.RE_HEDGE],
            trigger_direction=re_dir,
            operator_editable=True,
            price_authority="trigger_price_raw",
        ),
        LineContractSpec(
            kind=ChartLineKind.CLOSE_REST,
            hedge_action=HEDGE_ACTION_BY_KIND[ChartLineKind.CLOSE_REST],
            trigger_direction=cr_dir,
            operator_editable=True,
            price_authority="trigger_price_raw",
        ),
        LineContractSpec(
            kind=ChartLineKind.DYNAMIC_BE,
            hedge_action=HEDGE_ACTION_BY_KIND[ChartLineKind.DYNAMIC_BE],
            trigger_direction="calculated",
            operator_editable=False,
            price_authority="exit_levels",
        ),
    ]
    return tuple(specs)


def is_operator_editable_hedge_action(hedge_action: str) -> bool:
    if hedge_action in CALCULATED_LINE_IDENTIFIERS:
        return False
    return hedge_action in OPERATOR_EDITABLE_HEDGE_ACTIONS