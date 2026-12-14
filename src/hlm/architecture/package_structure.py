"""Required on-disk V2 package layout (Phase 1a+)."""

from __future__ import annotations

from pathlib import Path

_PKG = Path(__file__).resolve().parents[1]

REQUIRED_COMPONENT_DIRS: tuple[str, ...] = (
    "core/models",
    "core/commands",
    "core/events",
    "core/state_machine",
    "core/trading_manager",
    "core/direction",
    "strategy/entry",
    "strategy/hedge",
    "strategy/partial_tp",
    "strategy/close_rest",
    "strategy/rehedge",
    "strategy/break_even",
    "exchange/bybit/rest",
    "exchange/bybit/websocket/public",
    "exchange/bybit/websocket/private",
    "exchange/bybit/orders",
    "execution",
    "positions",
    "accounting",
    "reconciliation",
    "safety",
    "persistence",
    "configuration",
    "chart",
    "preview",
    "architecture",
    "observability",
)

REQUIRED_README_SECTIONS: tuple[str, ...] = (
    "## Purpose",
    "## Owned state",
    "## Public interface",
    "## Allowed dependencies",
    "## Forbidden dependencies",
    "## Tests",
    "## Migration status",
)


def component_dir(rel: str) -> Path:
    return _PKG / rel


def missing_component_dirs(pkg_root: Path | None = None) -> list[str]:
    root = pkg_root or _PKG
    missing: list[str] = []
    for rel in REQUIRED_COMPONENT_DIRS:
        if not (root / rel).is_dir():
            missing.append(rel)
    return missing


def readme_violations(pkg_root: Path | None = None) -> list[str]:
    root = pkg_root or _PKG
    bad: list[str] = []
    for rel in REQUIRED_COMPONENT_DIRS:
        readme = root / rel / "README.md"
        if not readme.is_file():
            bad.append(f"missing README: {rel}/README.md")
            continue
        text = readme.read_text(encoding="utf-8")
        for section in REQUIRED_README_SECTIONS:
            if section not in text:
                bad.append(f"{rel}/README.md missing section {section}")
    return bad