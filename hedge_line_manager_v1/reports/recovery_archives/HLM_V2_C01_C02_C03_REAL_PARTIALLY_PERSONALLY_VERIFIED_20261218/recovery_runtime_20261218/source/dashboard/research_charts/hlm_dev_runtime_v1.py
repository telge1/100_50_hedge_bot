"""HLM development runtime — fail-closed pools root and order sandbox."""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any, Iterator

_PROD_POOLS = Path("/home/telgenbuescher/projects/pools+ob+delta_bot")
_DEFAULT_DEV_POOLS = Path("/home/telgenbuescher/projects/orders_hlm_dev")

_MANUAL_LONGBOX_PREFIX = "research.manual_long_box_live_sync_v1"
_CANONICAL_PRICE_TICK = (
    "research/manual_long_box_live_sync_v1/order_settings/price_tick.py"
)

_import_scope_lock = threading.Lock()
_price_tick_module: ModuleType | None = None


def _env_truthy(name: str) -> bool:
    return os.environ.get(name, "").strip() == "1"


def dev_mode_enabled() -> bool:
    return _env_truthy("HLM_DEV_MODE")


def sim_mode_enabled() -> bool:
    """HLM manual simulator (dev dashboard or production HLM_SIM_ENABLED)."""
    return dev_mode_enabled() or _env_truthy("HLM_SIM_ENABLED")


def resolve_canonical_hlm_pools_root() -> Path:
    """orders_hlm_dev tree for price_tick only — never production pool root."""
    raw = os.environ.get("HLM_CANONICAL_POOLS_ROOT", "").strip()
    if not raw:
        raw = str(_DEFAULT_DEV_POOLS)
    root = Path(raw).expanduser().resolve()
    if not root.is_dir():
        raise RuntimeError(f"HLM_CANONICAL_POOLS_ROOT does not exist: {root}")
    return root


def _shadow_research_path_entries() -> list[str]:
    """sys.path entries whose tree contains `research/__init__.py` (not orders_hlm_dev)."""
    try:
        pools = resolve_canonical_hlm_pools_root().resolve()
    except Exception:
        return []
    return _shadow_research_path_entries_except(pools)


def _shadow_research_path_entries_except(root: Path) -> list[str]:
    """sys.path entries with a shadow `research` package, excluding `root`."""
    root_s = str(root.resolve())
    out: list[str] = []
    for entry in sys.path:
        if not entry:
            continue
        try:
            base = Path(entry).resolve()
        except OSError:
            continue
        if str(base) == root_s:
            continue
        if (base / "research" / "__init__.py").is_file():
            out.append(entry)
    return out


@contextmanager
def _research_import_scope(root: Path) -> Iterator[Path]:
    root = root.resolve()
    root_s = str(root)
    with _import_scope_lock:
        saved_path = list(sys.path)
        saved_keys = [
            k
            for k in sys.modules
            if k == "research" or k.startswith("research.")
        ]
        for entry in _shadow_research_path_entries_except(root):
            while entry in sys.path:
                sys.path.remove(entry)
        while root_s in sys.path:
            sys.path.remove(root_s)
        sys.path.insert(0, root_s)
        for k in saved_keys:
            del sys.modules[k]
        try:
            yield root
        finally:
            sys.path[:] = saved_path


@contextmanager
def canonical_research_import_scope() -> Iterator[Path]:
    """Temporarily hide shadow `research` packages so orders_hlm_dev imports resolve."""
    with _research_import_scope(resolve_canonical_hlm_pools_root()) as root:
        yield root


@contextmanager
def manual_box_credentials_import_scope() -> Iterator[Path]:
    """Load Manual Long Box credentials from production pools tree (.env.local)."""
    with _research_import_scope(_PROD_POOLS) as root:
        yield root


def canonical_price_tick_module() -> ModuleType:
    """Load canonical price_tick.py without importing manual_long_box package __init__."""
    global _price_tick_module
    if _price_tick_module is not None:
        return _price_tick_module
    root = resolve_canonical_hlm_pools_root().resolve()
    path = root / _CANONICAL_PRICE_TICK
    if not path.is_file():
        raise RuntimeError(f"canonical price_tick missing: {path}")
    spec = importlib.util.spec_from_file_location("hlm_canonical_price_tick_v1", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load price_tick from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _price_tick_module = mod
    return mod


def warm_canonical_hlm_imports() -> dict[str, Any]:
    """Startup smoke: tick module reachable under HLM_DEV_POOLS_ROOT."""
    mod = canonical_price_tick_module()
    return {
        "ok": True,
        "price_tick": str((resolve_canonical_hlm_pools_root() / _CANONICAL_PRICE_TICK).resolve()),
        "sample_round": mod.round_price_to_tick(0.057913, 0.00001),
    }


def ensure_canonical_research_import_path(*, purge_shadowed: bool = True) -> Path:
    """Back-compat alias: warm tick module; full tree imports need canonical_research_import_scope()."""
    warm_canonical_hlm_imports()
    return resolve_pools_root().resolve()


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


def resolve_hlm_sim_data_dir(default_parent: Path) -> Path:
    """HLM JSON stores only — does not relocate production drawings.json."""
    if dev_mode_enabled():
        return resolve_user_data_dir(default_parent)
    if _env_truthy("HLM_SIM_ENABLED"):
        raw = os.environ.get("HLM_SIM_USER_DATA_DIR", "").strip()
        if raw:
            path = Path(raw).expanduser().resolve()
        else:
            path = default_parent / "hlm_sim_prod_v1"
        path.mkdir(parents=True, exist_ok=True)
        return path
    return default_parent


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