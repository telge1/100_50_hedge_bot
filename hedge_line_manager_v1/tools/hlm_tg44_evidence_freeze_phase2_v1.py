#!/usr/bin/env python3
"""Build TG44 Phase-2 replay checkpoint (P0/1 evidence bytes unchanged)."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
P0 = _REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_0_1_20261222"
P2 = _REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_2_20261222"
TERMINAL_SRC = (
    _REPO
    / "hedge_line_manager_v1/reports/log_audit_TG44_20261222/TG44_TERMINAL_EXECUTION_EXCHANGE_EVIDENCE.json"
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ev = P2 / "evidence"
    ev.mkdir(parents=True, exist_ok=True)

    terminal_dst = ev / "tg44_terminal_execution_exchange_evidence.json"
    shutil.copy2(TERMINAL_SRC, terminal_dst)

    preview_src = P0 / "evidence/milestone_preview_slim.json"
    preview_dst = ev / "tg44_preview_pre_start.json"
    preview_doc = json.loads(preview_src.read_text(encoding="utf-8"))
    preview_doc["_fixture_provenance"] = {
        "kind": "PRE_START_PREVIEW_FROM_P0_SLIM",
        "source_artifact": "milestone_preview_slim.json",
        "reconstructed": False,
    }
    preview_dst.write_text(json.dumps(preview_doc, indent=2) + "\n", encoding="utf-8")

    import importlib.util

    prev_helper = Path(__file__).resolve().parents[2] / "dashboard/research_charts/tests/hlm_tg44_replay_preview_v1.py"
    spec_p = importlib.util.spec_from_file_location("hlm_tg44_replay_preview_v1", prev_helper)
    assert spec_p and spec_p.loader
    prev_mod = importlib.util.module_from_spec(spec_p)
    import sys

    sys.modules["hlm_tg44_replay_preview_v1"] = prev_mod
    spec_p.loader.exec_module(prev_mod)
    synth_path = prev_mod.write_p2_synthetic_checkpoint()

    import importlib.util

    tb_path = Path(__file__).resolve().parent / "hlm_tg44_replay_timeline_builder_v1.py"
    spec = importlib.util.spec_from_file_location("hlm_tg44_replay_timeline_builder_v1", tb_path)
    assert spec and spec.loader
    tb_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tb_mod)

    tl = tb_mod.build_unified_timeline(p0_evidence=P0 / "evidence", terminal_evidence=terminal_dst)
    tb_mod.write_timeline(ev / "tg44_unified_timeline.json", tl)

    prod_flags: dict[str, Any] = {
        "source": "HLM_V2_AUTHORITY_PERFORMANCE_P1_PRODUCTION_REAL_REARM_20261222 documented TG44 runtime",
        "HLM_LIVE_REAL_WRITES": "1",
        "HLM_LIVE_USER_REAL_ARMED": "1",
        "HLM_AUTONOMOUS_OBSERVE_ONLY": "0",
        "HLM_AUTONOMOUS_WORKER_ENABLED": "1",
        "HLM_LIVE_V1_POLICY": "1",
        "HLM_COOPERATIVE_YIELD_ENABLED": "1",
        "HLM_WS_FAST_EXECUTION_ENABLED": "1",
        "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
        "HLM_TEST_ALLOW_EXCHANGE_MOCK": "1",
        "known_worker_on_alt_errors": [
            "wake/yield ordering may differ from deterministic replay",
            "historical 22s coordinator spikes are NOT replay latency",
        ],
    }
    (ev / "production_runtime_flags_tg44.json").write_text(json.dumps(prod_flags, indent=2) + "\n", encoding="utf-8")

    manifest = {
        "phase": "TG44_TRACE_ANCHORED_REPLAY_PHASE_2",
        "baseline_functional_sha": "e6848ed0f75c83f2facbb52f82b38e4c22b80bb2",
        "phase0_1_readonly_ref": str(P0.relative_to(_REPO)),
        "trade_generation": 44,
        "artifacts": {
            "tg44_terminal_execution_exchange_evidence.json": {"sha256": _sha256(terminal_dst)},
            "tg44_unified_timeline.json": {"event_count": len(tl), "sha256": _sha256(ev / "tg44_unified_timeline.json")},
            "tg44_preview_pre_start.json": {"sha256": _sha256(preview_dst)},
            "production_runtime_flags_tg44.json": {"sha256": _sha256(ev / "production_runtime_flags_tg44.json")},
        },
        "p0_1_manifest_sha256": _sha256(P0 / "evidence/EVIDENCE_MANIFEST.json"),
        "unverified": [
            {
                "kind": "UNVERIFIED_DUPLICATE_EXEC_ID_CONFLICT",
                "exec_id": "58e3628f-13f1-4e04-9ac5-543b2d3f4319",
                "note": "Two REST execution rows, distinct orderId/side — keep separate ws_ingress events in replay",
            },
            {
                "kind": "UNVERIFIED_PARENT_CHILD_ORDER_BINDING",
                "note": "execution_list_by_parent_leg_row_counts zero — not invented in FakeOM",
            },
        ],
    }
    (ev / "EVIDENCE_MANIFEST_PHASE2.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    P2.mkdir(parents=True, exist_ok=True)
    report = P2 / "PHASE_2_REPORT.md"
    if not report.is_file():
        report.write_text(
            "# TG44 Trace-Anchored Replay Phase 2\n\n**Status:** `TG44_REPLAY_PHASE_2_QA_PENDING`\n",
            encoding="utf-8",
        )
    print(json.dumps({"ok": True, "checkpoint": str(P2), "timeline_events": len(tl)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())