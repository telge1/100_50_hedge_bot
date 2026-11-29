"""Load EMA59 BT-P5 pilot overlay into TRP drawings (isolated)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
OVERLAY_PATH = REPO_ROOT / "results/phase_ema59_bt_p5_pilot_v1/overlay_variant_a.json"
SOURCE = "ema59_bt_p5_pilot_overlay_v1"
STRATEGY_ID = "ema59_long_rebound_pilot_v1"
DRAWING_PREFIX = "ema59p5-"


def load_overlay_bundle() -> dict[str, Any] | None:
    if not OVERLAY_PATH.is_file():
        return None
    return json.loads(OVERLAY_PATH.read_text(encoding="utf-8"))


def build_drawing_specs(bundle: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    from datetime import datetime, timezone

    def _dt(v: Any) -> datetime:
        if isinstance(v, datetime):
            return v
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc)

    positions = []
    for spec in bundle.get("position_specs") or []:
        row = dict(spec)
        row["start"] = _dt(row["start"])
        row["end"] = _dt(row["end"])
        positions.append(row)
    markers = list(bundle.get("marker_specs") or [])
    hlines: list[dict[str, Any]] = []
    for pos in positions:
        pos.setdefault("metadata", {})
        pos["metadata"]["origin"] = SOURCE
        pos["metadata"]["strategy_id"] = STRATEGY_ID
    return positions, hlines, markers


def is_ema59_pilot_drawing(drawing: dict[str, Any]) -> bool:
    meta = drawing.get("metadata") or {}
    if meta.get("origin") == SOURCE:
        return True
    did = str(drawing.get("id") or drawing.get("drawing_id") or "")
    return did.startswith(DRAWING_PREFIX)
