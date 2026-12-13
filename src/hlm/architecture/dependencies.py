"""Dependency direction rules and static validation for ``src/hlm``."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Iterable

_PKG_ROOT = Path(__file__).resolve().parents[1]
_ARCH_DATA = Path(__file__).resolve().parent / "data"


class Layer(IntEnum):
    MODELS = 1
    COMMANDS_EVENTS = 2
    STATE_MACHINE = 3
    ARCHITECTURE = 4
    LEGACY_BRIDGE = 99  # research_charts imports allowed only in bridge modules


FORBIDDEN_HLM_IMPORTS_IN_SRC: tuple[re.Pattern[str], ...] = (
    re.compile(r"^hlm_live_real_execution_v1$"),
    re.compile(r"^hlm_canonical_order_manager_v1$"),
    re.compile(r"^hlm_autonomous_worker_v1$"),
)

ALLOWED_LEGACY_MODULES_STATE_MACHINE: frozenset[str] = frozenset(
    {
        "hlm_central_state_snapshot_v1",
        "hlm_hedge_lifecycle_v1",
    }
)

ALLOWED_LEGACY_MODULES_COORDINATOR: frozenset[str] = frozenset(
    {
        "hlm_trade_coordinator_v1",
    }
)


@dataclass(frozen=True, slots=True)
class ImportViolation:
    module_file: str
    imported: str
    reason: str


def _layer_for_path(rel: str) -> Layer:
    if rel.startswith("core/models/"):
        return Layer.MODELS
    if rel.startswith("core/commands/") or rel.startswith("core/events/"):
        return Layer.COMMANDS_EVENTS
    if rel.startswith("core/state_machine/"):
        return Layer.STATE_MACHINE
    if rel.startswith("core/trading_manager/"):
        return Layer.STATE_MACHINE
    if rel.startswith("architecture/") or rel.startswith("observability/"):
        return Layer.ARCHITECTURE
    return Layer.MODELS


def _iter_src_python(root: Path | None = None) -> Iterable[tuple[str, Path]]:
    base = root or _PKG_ROOT
    for path in sorted(base.rglob("*.py")):
        if path.name == "__init__.py" and path.parent == base:
            continue
        rel = path.relative_to(base).as_posix()
        yield rel, path


def _extract_hlm_imports(text: str) -> set[str]:
    found: set[str] = set()
    for m in re.finditer(r"from research_charts\.(hlm_\w+) import", text):
        found.add(m.group(1))
    for m in re.finditer(r"import research_charts\.(hlm_\w+)", text):
        found.add(m.group(1))
    return found


def validate_src_hlm_dependencies(pkg_root: Path | None = None) -> list[ImportViolation]:
    root = pkg_root or _PKG_ROOT
    violations: list[ImportViolation] = []
    for rel, path in _iter_src_python(root):
        text = path.read_text(encoding="utf-8")
        layer = _layer_for_path(rel)
        imports = _extract_hlm_imports(text)
        if layer in (Layer.MODELS, Layer.COMMANDS_EVENTS, Layer.ARCHITECTURE) and imports:
            for imp in sorted(imports):
                violations.append(
                    ImportViolation(rel, imp, f"layer {layer.name} must not import legacy runtime")
                )
        if layer == Layer.STATE_MACHINE:
            basename = Path(rel).name
            if "trading_manager" in rel:
                extra = imports - ALLOWED_LEGACY_MODULES_COORDINATOR
                if extra:
                    for imp in sorted(extra):
                        violations.append(ImportViolation(rel, imp, "trading_manager bridge allowlist"))
            else:
                for imp in sorted(imports - ALLOWED_LEGACY_MODULES_STATE_MACHINE):
                    violations.append(ImportViolation(rel, imp, "state_machine bridge import not allowlisted"))
                if basename == "facade.py":
                    extra = imports - ALLOWED_LEGACY_MODULES_STATE_MACHINE
                    if extra:
                        for imp in sorted(extra):
                            violations.append(ImportViolation(rel, imp, "facade may only import snapshot/lifecycle"))
        for imp in imports:
            for pat in FORBIDDEN_HLM_IMPORTS_IN_SRC:
                if pat.match(imp):
                    violations.append(ImportViolation(rel, imp, "forbidden legacy dependency"))
    return violations


def scan_legacy_mutual_imports(research_charts_dir: Path) -> list[tuple[str, str]]:
    mods = {p.stem for p in research_charts_dir.glob("hlm_*.py")}
    edges: dict[str, set[str]] = {m: set() for m in mods}
    for p in research_charts_dir.glob("hlm_*.py"):
        text = p.read_text(encoding="utf-8", errors="replace")
        src = p.stem
        for m in re.finditer(r"from \.(hlm_\w+) import", text):
            dst = m.group(1)
            if dst in mods:
                edges[src].add(dst)
    return sorted((a, b) for a in mods for b in edges[a] if a in edges[b] and a < b)


def load_legacy_mutual_import_baseline() -> list[tuple[str, str]]:
    path = _ARCH_DATA / "legacy_mutual_imports_baseline.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    pairs = payload.get("mutual_import_pairs") or []
    return [(str(a), str(b)) for a, b in pairs]


def load_persistence_writers_baseline() -> list[str]:
    path = _ARCH_DATA / "persistence_writers_baseline.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [str(x) for x in payload.get("save_real_session_callers") or []]