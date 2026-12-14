#!/usr/bin/env python3
"""Regenerate V2 architecture baseline metrics from legacy ``dashboard/research_charts``."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RC = REPO / "dashboard" / "research_charts"
OUT = REPO / "src" / "hlm" / "architecture" / "data" / "architecture_metrics_baseline.json"


def _mutual_pairs() -> list[list[str]]:
    mods = {p.stem for p in RC.glob("hlm_*.py")}
    edges: dict[str, set[str]] = defaultdict(set)
    for p in RC.glob("hlm_*.py"):
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"from \.(hlm_\w+) import", text):
            dst = m.group(1)
            if dst in mods:
                edges[p.stem].add(dst)
    return [[a, b] for a in sorted(mods) for b in sorted(edges[a]) if a in edges[b] and a < b]


def _edge_count() -> int:
    mods = {p.stem for p in RC.glob("hlm_*.py")}
    count = 0
    for p in RC.glob("hlm_*.py"):
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"from \.(hlm_\w+) import", text):
            if m.group(1) in mods:
                count += 1
    return count


def _grep_paths(pattern: str) -> list[str]:
    out: list[str] = []
    for p in RC.rglob("hlm_*.py"):
        if pattern in p.read_text(encoding="utf-8", errors="replace"):
            out.append(p.relative_to(REPO).as_posix())
    return sorted(out)


def _save_real_session_callers() -> list[str]:
    """Call sites plus legacy store bridge (re-export only, no ``save_real_session(`` token)."""
    callers = _grep_paths("save_real_session(")
    store_bridge = (RC / "hlm_live_real_store_v1.py").relative_to(REPO).as_posix()
    if store_bridge not in callers:
        callers.append(store_bridge)
    return sorted(callers)


def main() -> int:
    payload = {
        "functional_reference_commit": "599d08ef8f1f3ced73caf3e1bbf532481d50c840",
        "hlm_module_count": len(list(RC.glob("hlm_*.py"))),
        "internal_dependency_edges": _edge_count(),
        "mutual_import_pairs": _mutual_pairs(),
        "mutual_import_pair_count": len(_mutual_pairs()),
        "save_real_session_callers": _save_real_session_callers(),
        "save_preview_callers": _grep_paths("save_preview("),
        "hlm_live_real_execution_references": _grep_paths("hlm_live_real_execution_v1"),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    # companion files used by existing tests
    (OUT.parent / "legacy_mutual_imports_baseline.json").write_text(
        json.dumps(
            {
                "functional_reference_commit": payload["functional_reference_commit"],
                "module_count": payload["hlm_module_count"],
                "mutual_import_pairs": payload["mutual_import_pairs"],
                "mutual_import_pair_count": payload["mutual_import_pair_count"],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (OUT.parent / "persistence_writers_baseline.json").write_text(
        json.dumps(
            {
                "functional_reference_commit": payload["functional_reference_commit"],
                "save_real_session_callers": payload["save_real_session_callers"],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"ok": True, "out": str(OUT), "mutual": payload["mutual_import_pair_count"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())