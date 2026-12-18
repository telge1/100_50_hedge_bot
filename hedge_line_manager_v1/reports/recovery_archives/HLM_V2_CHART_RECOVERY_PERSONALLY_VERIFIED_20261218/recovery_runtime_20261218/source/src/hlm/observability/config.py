"""Log destination configuration (runtime paths outside Git)."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .components import ComponentId

_MAIN_ROTATE_BYTES = 20 * 1024 * 1024
_MAIN_ROTATE_BACKUPS = 5
_ERROR_ROTATE_BYTES = 10 * 1024 * 1024
_ERROR_ROTATE_BACKUPS = 5
_COMPONENT_ROTATE_BYTES = 10 * 1024 * 1024
_COMPONENT_ROTATE_BACKUPS = 3
_DEFAULT_RETENTION_DAYS = 14
_DEFAULT_RETENTION_INTERVAL_SEC = 6 * 3600
_DEFAULT_QUEUE_MAX = 4096
# Legacy single-tier override (tests / operator shorthand).
_DEFAULT_ROTATE_BYTES = _COMPONENT_ROTATE_BYTES
_DEFAULT_BACKUP_COUNT = _COMPONENT_ROTATE_BACKUPS


@dataclass(frozen=True, slots=True)
class ObservabilityConfig:
    log_root: Path
    default_level: str
    component_levels: dict[str, str]
    rotation_max_bytes: int
    rotation_backup_count: int
    queue_maxsize: int
    enable_files: bool
    retention_days: int
    retention_enabled: bool
    retention_interval_sec: float
    rotation_tier_override: bool

    def log_path_for(self, component: ComponentId) -> Path:
        mapping = _COMPONENT_FILES.get(component, f"{component.value}.log")
        return self.log_root / mapping

    def rotation_for(self, component: ComponentId) -> tuple[int, int]:
        if self.rotation_tier_override:
            return self.rotation_max_bytes, self.rotation_backup_count
        if component == ComponentId.GLOBAL:
            return _MAIN_ROTATE_BYTES, _MAIN_ROTATE_BACKUPS
        if component == ComponentId.GLOBAL_ERROR:
            return _ERROR_ROTATE_BYTES, _ERROR_ROTATE_BACKUPS
        return _COMPONENT_ROTATE_BYTES, _COMPONENT_ROTATE_BACKUPS


_COMPONENT_FILES: dict[ComponentId, str] = {
    ComponentId.GLOBAL: "hlm_app.log",
    ComponentId.GLOBAL_ERROR: "hlm_error.log",
    ComponentId.TRADING_MANAGER: "trading_manager.log",
    ComponentId.STATE_MACHINE: "state_machine.log",
    ComponentId.STRATEGY_BREAK_EVEN: "strategy_break_even.log",
    ComponentId.STRATEGY_HEDGE: "strategy_hedge.log",
    ComponentId.STRATEGY_PARTIAL_TP: "strategy_partial_tp.log",
    ComponentId.STRATEGY_ENTRY: "strategy_entry.log",
    ComponentId.STRATEGY_CLOSE_REST: "strategy_close_rest.log",
    ComponentId.STRATEGY_REHEDGE: "strategy_rehedge.log",
    ComponentId.WEBSOCKET_PUBLIC: "websocket_public.log",
    ComponentId.WEBSOCKET_PRIVATE: "websocket_private.log",
    ComponentId.REST_ADAPTER: "rest_adapter.log",
    ComponentId.ORDER_EXECUTION: "order_execution.log",
    ComponentId.POSITION_AUTHORITY: "position_authority.log",
    ComponentId.ACCOUNTING: "accounting.log",
    ComponentId.RECONCILIATION: "reconciliation.log",
    ComponentId.PERSISTENCE: "persistence.log",
    ComponentId.CHART: "chart.log",
    ComponentId.PREVIEW: "preview.log",
    ComponentId.SAFETY: "safety.log",
    ComponentId.EXECUTION_TRACE_BRIDGE: "execution_trace_bridge.log",
}


def default_log_root() -> Path:
    """Runtime directory; never under tracked ``src/``."""
    env = os.environ.get("HLM_OBSERVABILITY_LOG_ROOT", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return Path(tempfile.gettempdir()) / "hlm_v2_observability"


def diagnostic_log_basenames() -> frozenset[str]:
    return frozenset(_COMPONENT_FILES.values())


def load_observability_config() -> ObservabilityConfig:
    levels_raw = os.environ.get("HLM_OBSERVABILITY_COMPONENT_LEVELS", "")
    component_levels: dict[str, str] = {}
    if levels_raw.strip():
        for part in levels_raw.split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                component_levels[k.strip()] = v.strip().upper()
    enable = os.environ.get("HLM_OBSERVABILITY_ENABLE_FILES", "1").strip() not in ("0", "false", "False")
    tier_override = "HLM_OBSERVABILITY_ROTATE_BYTES" in os.environ or "HLM_OBSERVABILITY_ROTATE_BACKUPS" in os.environ
    retention_enabled = os.environ.get("HLM_OBSERVABILITY_RETENTION_ENABLE", "1").strip() not in (
        "0",
        "false",
        "False",
    )
    return ObservabilityConfig(
        log_root=default_log_root(),
        default_level=os.environ.get("HLM_OBSERVABILITY_LEVEL", "INFO").strip().upper() or "INFO",
        component_levels=component_levels,
        rotation_max_bytes=int(os.environ.get("HLM_OBSERVABILITY_ROTATE_BYTES", str(_DEFAULT_ROTATE_BYTES))),
        rotation_backup_count=int(os.environ.get("HLM_OBSERVABILITY_ROTATE_BACKUPS", str(_DEFAULT_BACKUP_COUNT))),
        queue_maxsize=int(os.environ.get("HLM_OBSERVABILITY_QUEUE_MAX", str(_DEFAULT_QUEUE_MAX))),
        enable_files=enable,
        retention_days=int(os.environ.get("HLM_OBSERVABILITY_RETENTION_DAYS", str(_DEFAULT_RETENTION_DAYS))),
        retention_enabled=retention_enabled,
        retention_interval_sec=float(
            os.environ.get("HLM_OBSERVABILITY_RETENTION_INTERVAL_SEC", str(_DEFAULT_RETENTION_INTERVAL_SEC))
        ),
        rotation_tier_override=tier_override,
    )