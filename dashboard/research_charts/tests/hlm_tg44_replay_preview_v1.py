"""TG44 replay preview fixtures — STALE frozen artifact vs synthetic post-finalize (test-only)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[3]
_P0_SLIM = (
    _REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints"
    / "HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_0_1_20261222/evidence/milestone_preview_slim.json"
)
_P2_SYNTH = (
    _REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints"
    / "HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_2_20261222/evidence/tg44_preview_post_finalize_synthetic.json"
)

SYNTHETIC_META_KEY = "_replay_fixture_provenance"


def load_stale_pre_start_preview() -> dict[str, Any]:
    """Frozen production pre-finalize snapshot (sync STALE) — negative START control."""
    return json.loads(_P0_SLIM.read_text(encoding="utf-8"))


def build_post_finalize_synthetic_preview(base: dict[str, Any] | None = None) -> dict[str, Any]:
    """Replicate production finalize *outcome* for isolated replay (not historical exchange evidence)."""
    doc = copy.deepcopy(base or load_stale_pre_start_preview())
    checked_at = (doc.get("sync_state") or {}).get("checked_at")
    doc["sync_state"] = {
        "status": "SYNCED",
        "reasons": [],
        "missing_sim_drawing_ids": [],
        "checked_at": checked_at,
    }
    doc["status"] = "PREVIEW"
    doc["execution_locked"] = True
    action_lines = copy.deepcopy(doc.get("action_lines") or [])
    doc[SYNTHETIC_META_KEY] = {
        "kind": "SYNTHETIC_POST_FINALIZE_PREVIEW",
        "reconstructed": True,
        "note": "Production finalize ran with workspace session; frozen slim was STALE pre-finalize",
        "source_artifact": "milestone_preview_slim.json",
    }
    try:
        from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation

        rebuild_order_preparation(doc, body={"readiness_variant": "B"})
    except Exception:
        pass
    if action_lines and not doc.get("action_lines"):
        doc["action_lines"] = action_lines
    doc.setdefault(
        "readiness",
        {
            "data_source": "MOCK_REPLAY",
            "exchange_verification": "REPLAY_FIXTURE",
            "symbol": doc.get("symbol") or "DOGEUSDT",
        },
    )
    doc.setdefault("exchange_preflight", {"ok": True, "source": "tg44_replay_synthetic"})
    doc["exchange_blockers"] = []
    doc["policy_blockers"] = []
    doc["safety_blockers"] = []
    doc["real_arm_blockers"] = []
    return doc


def write_p2_synthetic_checkpoint() -> Path:
    """Idempotent write of P2 synthetic preview JSON (does not alter P0 bytes)."""
    doc = build_post_finalize_synthetic_preview()
    _P2_SYNTH.parent.mkdir(parents=True, exist_ok=True)
    _P2_SYNTH.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return _P2_SYNTH


def load_post_finalize_preview() -> dict[str, Any]:
    if not _P2_SYNTH.is_file():
        write_p2_synthetic_checkpoint()
    return json.loads(_P2_SYNTH.read_text(encoding="utf-8"))