"""TG44 Phase-2 replay fixtures (P2 checkpoint + read-only P0 references)."""

from __future__ import annotations

import json
import importlib.util
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[3]
CHECKPOINT_P2 = (
    _REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints"
    / "HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_2_20261222"
)
EVIDENCE_P2 = CHECKPOINT_P2 / "evidence"

from research_charts.tests import hlm_tg44_replay_fixtures_v1 as p0  # noqa: E402

SYM = p0.SYM
LIVE_SETUP_ID = p0.LIVE_SETUP_ID
HEDGE_SETUP_ID = p0.HEDGE_SETUP_ID
TRADE_GENERATION = p0.TRADE_GENERATION


def evidence_dir() -> Path:
    return EVIDENCE_P2


def load_manifest() -> dict[str, Any]:
    path = evidence_dir() / "EVIDENCE_MANIFEST_PHASE2.json"
    if not path.is_file():
        raise FileNotFoundError(f"TG44 Phase-2 manifest missing: {path} — run hlm_tg44_evidence_freeze_phase2_v1.py")
    return json.loads(path.read_text(encoding="utf-8"))


def load_json(name: str) -> Any:
    return json.loads((evidence_dir() / name).read_text(encoding="utf-8"))


def load_unified_timeline() -> list[dict[str, Any]]:
    return load_json("tg44_unified_timeline.json")


def load_terminal_evidence() -> dict[str, Any]:
    return load_json("tg44_terminal_execution_exchange_evidence.json")


def load_preview_pre_start() -> dict[str, Any]:
    return load_json("tg44_preview_pre_start.json")


def load_preview_post_finalize_synthetic() -> dict[str, Any]:
    from research_charts.tests.hlm_tg44_replay_preview_v1 import load_post_finalize_preview

    return load_post_finalize_preview()


def load_production_runtime_flags() -> dict[str, Any]:
    return load_json("production_runtime_flags_tg44.json")


def load_driver_module():
    import sys

    path = _REPO / "hedge_line_manager_v1/tools/hlm_tg44_trace_replay_driver_v1.py"
    name = "hlm_tg44_trace_replay_driver_v1"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod