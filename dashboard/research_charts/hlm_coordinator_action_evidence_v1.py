"""Coordinator action eligibility vs exchange evidence and canonical accounting."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_central_state_snapshot_v1 import (
    partial_tp_accounting_complete,
    partial_tp_exchange_fill_confirmed,
)


def _dec(val: Any) -> Decimal:
    if val is None or val == "":
        return Decimal("0")
    try:
        d = Decimal(str(val))
    except Exception:
        return Decimal("0")
    if not d.is_finite():
        return Decimal("0")
    return d


def coordinator_exposure_qtys(
    session_doc: dict[str, Any],
    *,
    accounting_long: Decimal | None = None,
    accounting_short: Decimal | None = None,
) -> tuple[Decimal, Decimal]:
    """Physical exposure for quantity gates — Position Authority when fresh, else session accounting."""
    long_q = accounting_long if accounting_long is not None else _dec(
        (session_doc.get("accounting") or {}).get("long_qty")
    )
    short_q = accounting_short if accounting_short is not None else _dec(
        (session_doc.get("accounting") or {}).get("short_qty")
    )
    pa = session_doc.get("position_authority") if isinstance(session_doc.get("position_authority"), dict) else {}
    if str(pa.get("freshness") or "") in ("fresh", "hint_only"):
        if pa.get("current_long_qty") is not None:
            long_q = _dec(pa.get("current_long_qty"))
        if pa.get("current_short_qty") is not None:
            short_q = _dec(pa.get("current_short_qty"))
    return long_q, short_q


def canonical_accounting_blocks_economics(session_doc: dict[str, Any]) -> tuple[bool, str]:
    if session_doc.get("execution_accounting_recovery_recommended"):
        return True, "execution_accounting_recovery_recommended"
    pending = session_doc.get("execution_accounting_pending") or {}
    if isinstance(pending, dict) and any(pending.values()):
        keys = [k for k, v in pending.items() if v]
        return True, "execution_accounting_pending:" + ",".join(keys[:4])
    disc = session_doc.get("accounting_position_discrepancy") or {}
    if isinstance(disc, dict) and disc.get("conflicts"):
        return True, "accounting_position_discrepancy"
    return False, ""


_ECONOMICS_ACTIONS = frozenset(
    {
        "DYNAMIC_BE_EXIT_SYNC",
        "INITIAL_LONG_TP_SYNC",
        "INITIAL_LONG_TP_SETUP_COMPLETION",
        "DL007_SHORT_REMAINDER",
    }
)


def economics_action_blocked(session_doc: dict[str, Any], action: str) -> tuple[bool, str]:
    if action not in _ECONOMICS_ACTIONS:
        return False, ""
    blocked, reason = canonical_accounting_blocks_economics(session_doc)
    return blocked, reason


def coordinator_action_evidence_matrix() -> dict[str, dict[str, str]]:
    """
    Precise eligibility inputs (not a second state machine).
    exchange_order = owned Order Authority terminal fill/partial evidence.
    physical_exposure = Position Authority / REST-confirmed qty.
  canonical_accounting = exact ledger / hedge_close_25_fill_confirmed where noted.
    """
    return {
        "MAIN_LONG_OPEN": {
            "physical_exposure": "required_after_fill",
            "exchange_order": "entry_fill_confirmed",
            "canonical_accounting": "required_for_economics",
        },
        "HEDGE_OPEN_50": {
            "physical_exposure": "hedge_leg_qty",
            "exchange_order": "hedge_open_fill_or_partial",
            "canonical_accounting": "preferred_not_global_block",
        },
        "HEDGE_CLOSE_25": {
            "physical_exposure": "hedge_leg_qty",
            "exchange_order": "not_filled_in_flight",
            "canonical_accounting": "not_required_to_submit",
        },
        "HEDGE_CLOSE_REST": {
            "physical_exposure": "hedge_leg_qty",
            "exchange_order": "partial_tp_exchange_fill_confirmed",
            "canonical_accounting": "not_required_to_arm",
        },
        "RE_HEDGE_50": {
            "physical_exposure": "hedge_leg_qty",
            "exchange_order": "partial_tp_ack_or_exchange_fill",
            "canonical_accounting": "not_required_to_submit",
        },
        "DYNAMIC_BE_EXIT_SYNC": {
            "physical_exposure": "both_legs_if_open",
            "exchange_order": "not_applicable",
            "canonical_accounting": "required_no_pending_deficit",
        },
        "DL007_SHORT_REMAINDER": {
            "physical_exposure": "short_leg_from_pa",
            "exchange_order": "not_applicable",
            "canonical_accounting": "required_no_pending_deficit",
        },
        "CLOSE_REST_QTY_AMEND": {
            "physical_exposure": "confirmed_short_exposure",
            "exchange_order": "close_rest_active",
            "canonical_accounting": "not_global_block",
        },
        "ORDER_TRIGGER_AMEND": {
            "physical_exposure": "not_required",
            "exchange_order": "mapped_owned_order",
            "canonical_accounting": "not_global_block",
        },
        "partial_tp_gate": {
            "exchange_fill_confirmed": "partial_tp_exchange_fill_confirmed",
            "accounting_complete": "partial_tp_accounting_complete (hedge_close_25_fill_confirmed)",
            "lifecycle_pending_represented": "tp_state TP_FILLED without ledger flag",
        },
    }


def coordinator_exchange_vs_accounting_summary(session_doc: dict[str, Any]) -> dict[str, Any]:
    from .hlm_hedge_lifecycle_v1 import merge_lifecycle

    lifecycle = merge_lifecycle(session_doc)
    blocked, block_reason = canonical_accounting_blocks_economics(session_doc)
    return {
        "partial_tp_exchange_fill_confirmed": partial_tp_exchange_fill_confirmed(
            session_doc=session_doc, lifecycle=lifecycle
        ),
        "partial_tp_accounting_complete": partial_tp_accounting_complete(session_doc),
        "economics_blocked": blocked,
        "economics_block_reason": block_reason or None,
        "exchange_lifecycle_confirmations": session_doc.get("exchange_lifecycle_confirmations"),
        "execution_accounting_pending": session_doc.get("execution_accounting_pending"),
    }