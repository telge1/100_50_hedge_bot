"""Defensive snapshot access — never invent flat from missing data."""

from __future__ import annotations

from typing import Any

from .constants import CONFIRMED_ACTIVE, CONFIRMED_FLAT, READ_FAILED, STALE, UNKNOWN
from .qty import qty_decimal


def safe_leg_qty(bundle: dict[str, Any] | None, *, leg: str) -> Any:
    if not isinstance(bundle, dict):
        return None
    key = f"current_{leg}_qty"
    if bundle.get(key) is not None:
        return bundle.get(key)
    return bundle.get(f"last_confirmed_{leg}_qty")


def safe_leg_state(bundle: dict[str, Any] | None, *, leg: str) -> str:
    if not isinstance(bundle, dict):
        return UNKNOWN
    state = bundle.get(f"{leg}_state")
    return str(state) if state else UNKNOWN


def is_rest_confirmed_flat(bundle: dict[str, Any] | None, *, leg: str) -> bool:
    """True only when REST path explicitly confirmed zero with fresh valid data."""
    if not isinstance(bundle, dict):
        return False
    if str(bundle.get("freshness") or "") != "fresh":
        return False
    if str(bundle.get("data_validity") or "") != "valid":
        return False
    flag = bundle.get(f"{leg}_rest_observed_flat")
    if flag is True:
        return True
    qty = qty_decimal(safe_leg_qty(bundle, leg=leg))
    state = safe_leg_state(bundle, leg=leg)
    return state == CONFIRMED_FLAT and qty is not None and qty == 0


def current_evidence_usable(bundle: dict[str, Any] | None) -> bool:
    if not isinstance(bundle, dict):
        return False
    freshness = str(bundle.get("freshness") or "")
    if freshness == "fresh":
        return True
    if freshness == "hint_only":
        return False
    if freshness == "stale":
        return bundle.get("current_long_qty") is not None or bundle.get("current_short_qty") is not None
    return False


def leg_trust_for_exit(bundle: dict[str, Any] | None, *, leg: str) -> bool:
    """Exit decisions require fresh REST or explicit authoritative flags (always false here)."""
    if not isinstance(bundle, dict):
        return False
    if bool(bundle.get(f"{leg}_exit_authoritative")):
        return True
    state = safe_leg_state(bundle, leg=leg)
    if state in (READ_FAILED, STALE, UNKNOWN):
        return False
    return is_rest_confirmed_flat(bundle, leg=leg) or state == CONFIRMED_ACTIVE