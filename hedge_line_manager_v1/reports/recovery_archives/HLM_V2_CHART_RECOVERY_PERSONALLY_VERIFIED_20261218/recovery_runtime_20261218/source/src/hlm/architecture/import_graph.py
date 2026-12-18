"""Build and validate the ``src/hlm`` import graph (AST-based)."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .component_ids import component_id, is_calculator_purity_module, module_dotted_name
from .import_analysis import ResolvedImport, analyze_source
from .policy import (
    FORBIDDEN_LEGACY_MODULE_NAMES,
    LAYERS_NO_LEGACY,
    LEGACY_BRIDGE_EXCEPTIONS,
    calculator_import_allowed,
    is_legacy_bridge_allowed,
    is_upward_dependency,
    legacy_hlm_module_name,
    target_component_for_import,
)

_PKG_ROOT = Path(__file__).resolve().parents[1]
_ARCH_DATA = Path(__file__).resolve().parent / "data"


@dataclass(frozen=True, slots=True)
class ArchitectureViolation:
    rule_id: str
    source_rel: str
    lineno: int
    detail: str
    target: str | None = None


@dataclass
class ImportGraphMetrics:
    module_count: int = 0
    internal_edges: int = 0
    cross_component_edges: int = 0
    module_cycles: list[list[str]] = field(default_factory=list)
    component_cycles: list[list[str]] = field(default_factory=list)
    legacy_edges: int = 0
    approved_legacy_exceptions: int = 0
    unresolved_dynamic_imports: int = 0
    policy_violations: int = 0


def iter_src_python(root: Path | None = None) -> Iterable[tuple[str, Path]]:
    base = root or _PKG_ROOT
    for path in sorted(base.rglob("*.py")):
        if path.name == "__init__.py" and path.parent == base:
            continue
        rel = path.relative_to(base).as_posix()
        yield rel, path


def _internal_target_module(imp: ResolvedImport) -> str | None:
    if imp.unresolved_dynamic or not imp.module:
        return None
    mod = imp.module
    if mod.startswith("hlm."):
        return mod
    return None


def _find_cycles(edges: dict[str, set[str]]) -> list[list[str]]:
    cycles: list[list[str]] = []
    visited: set[str] = set()
    stack: set[str] = set()
    path: list[str] = []

    def dfs(node: str) -> None:
        if node in stack:
            idx = path.index(node)
            cyc = path[idx:] + [node]
            if len(cyc) > 2:
                norm = cyc[:-1]
                if norm not in cycles:
                    cycles.append(norm)
            return
        if node in visited:
            return
        visited.add(node)
        stack.add(node)
        path.append(node)
        for nxt in sorted(edges.get(node, ())):
            dfs(nxt)
        path.pop()
        stack.remove(node)

    for n in sorted(edges):
        dfs(n)
    return cycles


def validate_imports(
    files: Iterable[tuple[str, str]] | None = None,
    *,
    pkg_root: Path | None = None,
) -> tuple[list[ArchitectureViolation], ImportGraphMetrics]:
    if files is None:
        file_list = [(rel, path.read_text(encoding="utf-8")) for rel, path in iter_src_python(pkg_root)]
    else:
        file_list = list(files)
    violations: list[ArchitectureViolation] = []
    metrics = ImportGraphMetrics(module_count=len(file_list))
    module_edges: dict[str, set[str]] = defaultdict(set)
    component_edges: dict[str, set[str]] = defaultdict(set)

    for rel, text in file_list:
        src_comp = component_id(rel)
        for imp in analyze_source(rel, text):
            tgt_mod = imp.module
            if imp.unresolved_dynamic:
                metrics.unresolved_dynamic_imports += 1
                violations.append(
                    ArchitectureViolation(
                        "RULE_DYNAMIC_UNRESOLVED",
                        rel,
                        imp.lineno,
                        "dynamic import module not statically resolved",
                    )
                )
                continue
            leg = legacy_hlm_module_name(tgt_mod)
            if leg:
                metrics.legacy_edges += 1
                if leg in FORBIDDEN_LEGACY_MODULE_NAMES:
                    violations.append(
                        ArchitectureViolation(
                            "RULE_FORBIDDEN_LEGACY",
                            rel,
                            imp.lineno,
                            "forbidden legacy module",
                            leg,
                        )
                    )
                elif is_legacy_bridge_allowed(rel, leg):
                    metrics.approved_legacy_exceptions += 1
                elif src_comp in LAYERS_NO_LEGACY:
                    violations.append(
                        ArchitectureViolation(
                            "RULE_LEGACY_NOT_ALLOWED",
                            rel,
                            imp.lineno,
                            f"layer {src_comp} may not import legacy runtime",
                            leg,
                        )
                    )
                else:
                    violations.append(
                        ArchitectureViolation(
                            "RULE_LEGACY_NOT_ALLOWLISTED",
                            rel,
                            imp.lineno,
                            "legacy import not on bridge allowlist",
                            leg,
                        )
                    )
            if tgt_mod and tgt_mod.split(".")[0] in {"research_charts", "dashboard"}:
                if src_comp in LAYERS_NO_LEGACY or is_calculator_purity_module(rel):
                    violations.append(
                        ArchitectureViolation(
                            "RULE_LEGACY_RUNTIME",
                            rel,
                            imp.lineno,
                            "research_charts/dashboard import",
                            tgt_mod,
                        )
                    )
            if is_calculator_purity_module(rel) and not imp.in_type_checking:
                dst_c = target_component_for_import(tgt_mod) if tgt_mod and tgt_mod.startswith("hlm.") else None
                same_component = dst_c == src_comp
                ok, reason = calculator_import_allowed(tgt_mod, in_type_checking=imp.in_type_checking)
                if same_component:
                    ok = True
                if not ok:
                    violations.append(
                        ArchitectureViolation(
                            "RULE_CALCULATOR_PURITY",
                            rel,
                            imp.lineno,
                            reason,
                            tgt_mod,
                        )
                    )
            internal = _internal_target_module(imp)
            if internal:
                module_edges[module_dotted_name(rel)].add(internal)
                dst_c = target_component_for_import(internal)
                if dst_c:
                    if dst_c == src_comp:
                        pass
                    elif not imp.in_type_checking and is_upward_dependency(src_comp, dst_c):
                        violations.append(
                            ArchitectureViolation(
                                "RULE_LAYER_UPWARD",
                                rel,
                                imp.lineno,
                                f"{src_comp} must not depend on {dst_c}",
                                internal,
                            )
                        )
                    if dst_c != src_comp:
                        component_edges[src_comp].add(dst_c)
                        metrics.cross_component_edges += 1
                    metrics.internal_edges += 1

    metrics.module_cycles = _find_cycles(module_edges)
    for cyc in metrics.module_cycles:
        if len(cyc) == 2:
            violations.append(
                ArchitectureViolation(
                    "RULE_MODULE_CYCLE",
                    cyc[0].replace(".", "/") + ".py",
                    0,
                    f"module cycle with {cyc[1]}",
                    cyc[1],
                )
            )
        else:
            violations.append(
                ArchitectureViolation(
                    "RULE_MODULE_CYCLE",
                    cyc[0].replace(".", "/") + ".py",
                    0,
                    f"module cycle length {len(cyc)}: {' -> '.join(cyc)}",
                )
            )
    comp_cycles = _find_cycles(component_edges)
    metrics.component_cycles = comp_cycles
    for cyc in comp_cycles:
        if len(cyc) >= 2:
            violations.append(
                ArchitectureViolation(
                    "RULE_COMPONENT_CYCLE",
                    cyc[0],
                    0,
                    f"component cycle: {' -> '.join(cyc + [cyc[0]])}",
                )
            )
    metrics.policy_violations = len(violations)
    return violations, metrics


def validate_src_hlm_package(pkg_root: Path | None = None) -> tuple[list[ArchitectureViolation], ImportGraphMetrics]:
    return validate_imports(pkg_root=pkg_root or _PKG_ROOT)


def metrics_to_dict(metrics: ImportGraphMetrics) -> dict[str, object]:
    return {
        "module_count": metrics.module_count,
        "internal_edges": metrics.internal_edges,
        "cross_component_edges": metrics.cross_component_edges,
        "module_cycles": metrics.module_cycles,
        "component_cycles": metrics.component_cycles,
        "legacy_edges": metrics.legacy_edges,
        "approved_legacy_exceptions": metrics.approved_legacy_exceptions,
        "unresolved_dynamic_imports": metrics.unresolved_dynamic_imports,
        "policy_violations": metrics.policy_violations,
        "legacy_bridge_exceptions": [
            {
                "importer": e.importer_rel,
                "legacy_module": e.legacy_module,
                "inventory_ref": e.inventory_ref,
                "reason": e.reason,
            }
            for e in LEGACY_BRIDGE_EXCEPTIONS
        ],
    }


def write_v2_import_graph_snapshot(pkg_root: Path | None = None, out: Path | None = None) -> Path:
    """Write current AST metrics (does not modify legacy ``architecture_metrics_baseline.json``)."""
    _, metrics = validate_src_hlm_package(pkg_root)
    path = out or (_ARCH_DATA / "v2_import_graph_snapshot.json")
    payload = {
        "generator": "hlm.architecture.import_graph",
        "metrics": metrics_to_dict(metrics),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path