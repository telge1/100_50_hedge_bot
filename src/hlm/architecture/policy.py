"""Explicit dependency policy for AST enforcement."""

from __future__ import annotations

from dataclasses import dataclass

from .component_ids import component_id, is_calculator_purity_module


@dataclass(frozen=True, slots=True)
class LegacyBridgeException:
    """Approved temporary legacy import (inventory-documented)."""

    importer_rel: str
    legacy_module: str
    inventory_ref: str
    reason: str


# Layer rank — lower must not depend on higher (upward violation).
LAYER_RANK: dict[str, int] = {
    "core.models": 10,
    "core.commands": 20,
    "core.events": 20,
    "strategy.break_even": 30,
    "strategy.hedge": 30,
    "strategy.partial_tp": 30,
    "strategy.rehedge": 30,
    "strategy.close_rest": 30,
    "strategy.entry": 30,
    "core.direction": 32,
    "observability": 40,
    "exchange.bybit.rest": 45,
    "accounting": 47,
    "positions": 48,
    "chart": 49,
    "persistence": 53,
    "architecture": 40,
    "core.state_machine": 50,
    "safety": 52,
    "core.trading_manager": 55,
    "execution": 56,
    "hlm.root": 5,
    "hlm.other": 100,
}

FORBIDDEN_LEGACY_MODULE_NAMES: frozenset[str] = frozenset(
    {
        "hlm_live_real_execution_v1",
        "hlm_canonical_order_manager_v1",
        "hlm_autonomous_worker_v1",
    }
)

LEGACY_BRIDGE_EXCEPTIONS: tuple[LegacyBridgeException, ...] = (
    LegacyBridgeException(
        importer_rel="core/state_machine/facade.py",
        legacy_module="hlm_central_state_snapshot_v1",
        inventory_ref="LEG-003",
        reason="S0-S10 snapshot derivation bridge",
    ),
    LegacyBridgeException(
        importer_rel="core/state_machine/facade.py",
        legacy_module="hlm_hedge_lifecycle_v1",
        inventory_ref="LEG-003",
        reason="Lifecycle merge bridge",
    ),
    LegacyBridgeException(
        importer_rel="core/state_machine/legacy_bridge.py",
        legacy_module="hlm_central_state_snapshot_v1",
        inventory_ref="LEG-003",
        reason="Central snapshot derivation (single bridge)",
    ),
    LegacyBridgeException(
        importer_rel="core/state_machine/legacy_bridge.py",
        legacy_module="hlm_hedge_lifecycle_v1",
        inventory_ref="LEG-003",
        reason="Lifecycle merge (single bridge)",
    ),
    LegacyBridgeException(
        importer_rel="core/trading_manager/coordinator_facade.py",
        legacy_module="hlm_trade_coordinator_v1",
        inventory_ref="LEG-004",
        reason="Coordinator evaluation bridge",
    ),
    LegacyBridgeException(
        importer_rel="core/trading_manager/legacy_coordinator_bridge.py",
        legacy_module="hlm_trade_coordinator_v1",
        inventory_ref="LEG-004",
        reason="Coordinator evaluation (single bridge)",
    ),
)

# Approved cross-strategy numerics (Phase 1b–1.7).
APPROVED_STRATEGY_CALCULATOR_TARGETS: frozenset[str] = frozenset(
    {
        "hlm.strategy.hedge.calculator",
        "hlm.strategy.hedge.models",
    }
)

CALCULATOR_FORBIDDEN_PREFIXES: tuple[str, ...] = (
    "research_charts",
    "dashboard",
    "hlm.observability",
    "hlm.core.state_machine",
    "hlm.core.trading_manager",
    "hlm.core.commands",
    "hlm.core.events",
    "hlm.persistence",
    "hlm.execution",
    "hlm.preview",
    "logging",
    "pathlib",
    "socket",
    "urllib",
    "http",
    "requests",
    "httpx",
    "aiohttp",
)

CALCULATOR_FORBIDDEN_TOP_LEVEL: frozenset[str] = frozenset(
    {"requests", "httpx", "aiohttp", "socket", "logging", "pathlib"}
)

LAYERS_NO_LEGACY: frozenset[str] = frozenset(
    {
        "core.models",
        "core.commands",
        "core.events",
        "architecture",
        "observability",
        "strategy.break_even",
        "strategy.hedge",
        "strategy.partial_tp",
        "strategy.rehedge",
        "strategy.close_rest",
        "strategy.entry",
    }
)


def legacy_hlm_module_name(import_module: str | None) -> str | None:
    if not import_module:
        return None
    if import_module.startswith("research_charts."):
        tail = import_module.split(".", 1)[1]
        if tail.startswith("hlm_"):
            return tail.split(".")[0]
    if import_module.startswith("hlm_"):
        return import_module.split(".")[0]
    return None


def is_legacy_bridge_allowed(importer_rel: str, legacy_mod: str) -> bool:
    rel = importer_rel.replace("\\", "/")
    for exc in LEGACY_BRIDGE_EXCEPTIONS:
        if exc.importer_rel == rel and exc.legacy_module == legacy_mod:
            return True
    return False


def is_upward_dependency(src_component: str, dst_component: str) -> bool:
    if src_component == dst_component:
        return False
    src_rank = LAYER_RANK.get(src_component, 100)
    dst_rank = LAYER_RANK.get(dst_component, 100)
    return dst_rank > src_rank


def calculator_import_allowed(target_module: str | None, *, in_type_checking: bool) -> tuple[bool, str]:
    if not target_module:
        return True, ""
    if target_module == "hlm.core.fee_policy":
        return True, ""
    if in_type_checking and target_module.startswith("typing"):
        return True, ""
    root = target_module.split(".")[0]
    if root in CALCULATOR_FORBIDDEN_TOP_LEVEL:
        return False, f"forbidden top-level `{root}`"
    for prefix in CALCULATOR_FORBIDDEN_PREFIXES:
        if target_module == prefix or target_module.startswith(prefix + "."):
            if target_module in APPROVED_STRATEGY_CALCULATOR_TARGETS:
                continue
            return False, f"calculator purity: `{target_module}`"
    if target_module.startswith("hlm.") and not target_module.startswith("hlm.strategy."):
        return False, f"calculator may not import `{target_module}`"
    if target_module.startswith("hlm.strategy.") and target_module not in APPROVED_STRATEGY_CALCULATOR_TARGETS:
        # cross-strategy except approved hedge numerics
        if not target_module.startswith("hlm.strategy.hedge."):
            return False, f"unapproved strategy import `{target_module}`"
    return True, ""


def target_component_for_import(target_module: str | None) -> str | None:
    if not target_module or not target_module.startswith("hlm."):
        return None
    suffix = target_module[len("hlm.") :]
    if "." not in suffix:
        rel_path = f"{suffix}/__init__.py"
    else:
        rel_path = suffix.replace(".", "/") + ".py"
    cid = component_id(rel_path)
    if cid == "hlm.other":
        pkg_init = suffix.replace(".", "/") + "/__init__.py"
        alt = component_id(pkg_init)
        if alt != "hlm.other":
            return alt
    return cid