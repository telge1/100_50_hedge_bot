"""HLM REAL execution — canonical BybitOrderManager factory (Order Lab P6 pattern)."""

from __future__ import annotations

import inspect
import os
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

CANONICAL_CLASS_ID = "fixed_cycle_hedge_bot.order_manager.BybitOrderManager"
LEGACY_VENDOR_CLASS_ID = "core.bybit_order_manager.BybitOrderManager"

# Methods HlmLiveRealExecutor and exit paths require on the loaded instance.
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

# Optional — cancel by linkId falls back to open-order lookup elsewhere.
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
    """Read-only capability matrix for preflight (no exchange I/O)."""
    from order_engine.canonical import BybitOrderManager as CanonicalOM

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
    """Unauthenticated stub for capability / transport tests (no Bybit calls)."""
    from order_engine.canonical import BybitOrderManager

    return BybitOrderManager("", "")


def load_canonical_order_manager(*, require_credentials: bool = True) -> Any:
    """
  Load fixed_cycle_hedge_bot.order_manager.BybitOrderManager with Manual Long Box credentials.

  Same credential source as legacy build_order_manager; different OM class (Order Lab P6 fix).
    """
    from order_engine.canonical import BybitOrderManager

    if not require_credentials:
        return load_canonical_order_manager_stub()
    with hlm_dev.manual_box_credentials_import_scope():
        from research.manual_long_box_live_sync_v1.order_settings.config import load_settings

        settings = load_settings()
    om = BybitOrderManager(settings.api_key, settings.api_secret)
    if settings.environment.lower() == "testnet":
        om.base_url = "https://api-testnet.bybit.com"
    return om


def symbol_guard_path_configured() -> bool:
    raw = os.environ.get("HLM_SYMBOL_GUARD_PATH", "").strip()
    if raw:
        return True
    ud = os.environ.get("HLM_DEV_USER_DATA_DIR", "").strip()
    if ud:
        return True
    real = os.environ.get("HLM_LIVE_REAL_EXEC_DATA_DIR", "").strip()
    if real:
        return True
    return False


def symbol_guard_audit() -> dict[str, Any]:
    """Document guard state — does not block execution unless HLM_REQUIRE_SYMBOL_GUARD=1."""
    from .hlm_symbol_guard_env_v1 import ensure_symbol_guard_env_defaults, symbol_guard_paths_audit

    paths = symbol_guard_paths_audit()
    from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import _guard_path

    ensure_symbol_guard_env_defaults()

    path = _guard_path()
    require = os.environ.get("HLM_REQUIRE_SYMBOL_GUARD", "").strip() == "1"
    configured = path is not None
    ok = configured or not require
    return {
        "ok": ok,
        "require_env": require,
        "guard_path": str(path) if path else None,
        "error": None if configured else "no_guard_path",
        "env_paths": paths,
        "note": (
            "Watchdog uses hlm_active_live_symbols.json to avoid cancelling hlm-setup orders "
            "during unrelated bot safety sweeps."
        ),
    }