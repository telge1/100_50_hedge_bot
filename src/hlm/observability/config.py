"""Log destination configuration (runtime paths outside Git)."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .components import ComponentId

_DEFAULT_ROTATE_BYTES = 16 * 1024 * 1024
_DEFAULT_BACKUP_COUNT = 8
_DEFAULT_QUEUE_MAX = 4096


@dataclass(frozen=True, slots=True)
class ObservabilityConfig:
    log_root: Path
    default_level: str
    component_levels: dict[str, str]
    rotation_max_bytes: int
    rotation_backup_count: int
    queue_maxsize: int
    enable_files: bool

    def log_path_for(self, component: ComponentId) -> Path:
        mapping = _COMPONENT_FILES.get(component, f"{component.value}.log")
        return self.log_root / mapping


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


def load_observability_config() -> ObservabilityConfig:
    levels_raw = os.environ.get("HLM_OBSERVABILITY_COMPONENT_LEVELS", "")
    component_levels: dict[str, str] = {}
    if levels_raw.strip():
        for part in levels_raw.split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                component_levels[k.strip()] = v.strip().upper()
    enable = os.environ.get("HLM_OBSERVABILITY_ENABLE_FILES", "1").strip() not in ("0", "false", "False")
    return ObservabilityConfig(
        log_root=default_log_root(),
        default_level=os.environ.get("HLM_OBSERVABILITY_LEVEL", "INFO").strip().upper() or "INFO",
        component_levels=component_levels,
        rotation_max_bytes=int(os.environ.get("HLM_OBSERVABILITY_ROTATE_BYTES", str(_DEFAULT_ROTATE_BYTES))),
        rotation_backup_count=int(os.environ.get("HLM_OBSERVABILITY_ROTATE_BACKUPS", str(_DEFAULT_BACKUP_COUNT))),
        queue_maxsize=int(os.environ.get("HLM_OBSERVABILITY_QUEUE_MAX", str(_DEFAULT_QUEUE_MAX))),
        enable_files=enable,
    )