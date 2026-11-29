"""HLM development runtime — fail-closed pools root and order sandbox."""

from __future__ import annotations

import os
from pathlib import Path

_PROD_POOLS = Path("/home/telgenbuescher/projects/pools+ob+delta_bot")
_DEFAULT_DEV_POOLS = Path("/home/telgenbuescher/projects/orders_hlm_dev")


def _env_truthy(name: str) -> bool:
    return os.environ.get(name, "").strip() == "1"


def dev_mode_enabled() -> bool:
    return _env_truthy("HLM_DEV_MODE")


def resolve_pools_root() -> Path:
    """Return pools tree for manual_long_box imports.

    In HLM_DEV_MODE=1 requires HLM_DEV_POOLS_ROOT (no silent prod fallback).
    """
    if dev_mode_enabled():
        raw = os.environ.get("HLM_DEV_POOLS_ROOT", "").strip()
        if not raw:
            raise RuntimeError(
                "HLM_DEV_MODE=1 requires HLM_DEV_POOLS_ROOT "
                f"(expected e.g. {_DEFAULT_DEV_POOLS})"
            )
        root = Path(raw).expanduser().resolve()
        if not root.is_dir():
            raise RuntimeError(f"HLM_DEV_POOLS_ROOT does not exist: {root}")
        return root
    return _PROD_POOLS


def resolve_drawings_path(default: Path) -> Path:
    if dev_mode_enabled():
        raw = os.environ.get("HLM_DEV_DRAWINGS_PATH", "").strip()
        if raw:
            return Path(raw).expanduser().resolve()
    return default


def resolve_user_data_dir(default: Path) -> Path:
    if dev_mode_enabled():
        raw = os.environ.get("HLM_DEV_USER_DATA_DIR", "").strip()
        if not raw:
            raise RuntimeError(
                "HLM_DEV_MODE=1 requires HLM_DEV_USER_DATA_DIR for isolated drawings/settings"
            )
        path = Path(raw).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path
    return default


def assert_orders_sandbox() -> None:
    """Block live order writes in dev dashboard."""
    if not dev_mode_enabled():
        return
    if _env_truthy("HLM_DEV_ORDERS_ENABLED"):
        raise RuntimeError(
            "HLM_DEV_ORDERS_ENABLED=1 is forbidden in HLM isolated dev (no live orders)"
        )


def dev_runtime_banner() -> dict[str, str | bool]:
    pools = resolve_pools_root() if dev_mode_enabled() else _PROD_POOLS
    return {
        "hlm_dev_mode": dev_mode_enabled(),
        "pools_root": str(pools),
        "orders_sandbox": dev_mode_enabled(),
    }