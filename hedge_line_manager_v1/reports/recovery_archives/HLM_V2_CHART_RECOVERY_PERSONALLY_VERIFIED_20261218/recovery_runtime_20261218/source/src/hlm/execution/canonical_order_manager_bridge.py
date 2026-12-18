"""Canonical BybitOrderManager factory for REAL execution (credential scope via runtime ports)."""

from __future__ import annotations

import inspect
from typing import Any

from order_engine.canonical import BybitOrderManager as CanonicalOM

from .real_executor_ports import _extra

CANONICAL_CLASS_ID = "fixed_cycle_hedge_bot.order_manager.BybitOrderManager"
LEGACY_VENDOR_CLASS_ID = "core.bybit_order_manager.BybitOrderManager"

HLM_REQUIRED_ORDER_MANAGER_METHODS: tuple[str, ...] = (
    "place_limit_order",
    "place_market_order",
    "place_reduce_market_order",
    "_post",
    "cancel_order",
    "set_full_position_trading_stop",
    "fetch_positions",
    "fetch_open_orders",
)

HLM_OPTIONAL_ORDER_MANAGER_METHODS: tuple[str, ...] = (
    "cancel_order_by_link",
    "fetch_positions_direct",
    "set_short_stop_loss",
    "set_short_take_profit",
    "set_short_take_profit_limit",
    "set_long_stop_loss",
    "set_long_take_profit",
    "set_long_take_profit_limit",
)


def describe_order_manager(om: Any) -> dict[str, str]:
    return {
        "class": f"{om.__class__.__module__}.{om.__class__.__name__}",
        "path": inspect.getfile(om.__class__),
    }


def audit_order_manager_capabilities(om: Any) -> dict[str, Any]:
    desc = describe_order_manager(om)
    missing = [m for m in HLM_REQUIRED_ORDER_MANAGER_METHODS if not hasattr(om, m)]
    optional_missing = [m for m in HLM_OPTIONAL_ORDER_MANAGER_METHODS if not hasattr(om, m)]
    is_canonical = isinstance(om, CanonicalOM) or desc["class"] == CANONICAL_CLASS_ID
    legacy = desc["class"] == LEGACY_VENDOR_CLASS_ID
    return {
        "ok": is_canonical and not missing,
        "manager_class": desc["class"],
        "manager_path": desc["path"],
        "is_canonical_class": is_canonical,
        "is_legacy_vendor_class": legacy,
        "missing_required_methods": missing,
        "missing_optional_methods": optional_missing,
        "canonical_class_expected": CANONICAL_CLASS_ID,
    }


def load_canonical_order_manager_stub() -> Any:
    return CanonicalOM("", "")


def load_canonical_order_manager(*, require_credentials: bool = True) -> Any:
    if not require_credentials:
        return load_canonical_order_manager_stub()
    scope_cm = _extra("manual_box_credentials_import_scope")
    load_settings = _extra("load_manual_box_settings")
    with scope_cm():
        settings = load_settings()
    om = CanonicalOM(settings.api_key, settings.api_secret)
    if settings.environment.lower() == "testnet":
        om.base_url = "https://api-testnet.bybit.com"
    return om


__all__ = [
    "audit_order_manager_capabilities",
    "load_canonical_order_manager",
    "load_canonical_order_manager_stub",
]