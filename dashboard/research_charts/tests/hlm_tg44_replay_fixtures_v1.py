"""TG44 trace-anchored replay fixtures (checkpoint only — never production user_data)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[3]
CHECKPOINT = (
    _REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints"
    / "HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_0_1_20261222"
)
EVIDENCE = CHECKPOINT / "evidence"

SYM = "DOGEUSDT"
LIVE_SETUP_ID = "hlm-dogeusdt-baee881d-live"
HEDGE_SETUP_ID = "hlm-dogeusdt-baee881d"
TRADE_GENERATION = 44


def evidence_dir() -> Path:
    return EVIDENCE


def load_manifest() -> dict[str, Any]:
    path = evidence_dir() / "EVIDENCE_MANIFEST.json"
    if not path.is_file():
        raise FileNotFoundError(f"TG44 evidence manifest missing: {path} — run hlm_tg44_evidence_freeze_v1.py")
    return json.loads(path.read_text(encoding="utf-8"))


def load_json(name: str) -> Any:
    return json.loads((evidence_dir() / name).read_text(encoding="utf-8"))


def load_ws_replay_messages() -> list[dict[str, Any]]:
    return load_json("tg44_ws_replay_messages.json")


def load_accounting_apply_oracle() -> list[dict[str, Any]]:
    return load_json("tg44_accounting_apply_oracle.json")


def load_ist_oracle() -> dict[str, Any]:
    return load_json("oracle_ist_observed_e6848ed0.json")


def load_soll_contract() -> dict[str, Any]:
    return load_json("oracle_soll_regression_contract.json")


def ws_messages_from_replay_item(item: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    return dict(item["fast"]), dict(item["full"])


def milestone_session_pre_flat() -> dict[str, Any]:
    return load_json("milestone_session_pre_flat_20261222T111902Z.json")


def milestone_ledger_observed() -> dict[str, Any]:
    return load_json("milestone_worker_ledger_observed.json")


def milestone_preview_slim() -> dict[str, Any]:
    return load_json("milestone_preview_slim.json")