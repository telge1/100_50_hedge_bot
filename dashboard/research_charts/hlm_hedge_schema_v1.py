"""HLM hedge line metadata schema (preview only — no execution)."""

from __future__ import annotations

from typing import Any

try:
    from hlm.core.direction.models import HlmHedgeValidationError
except ImportError:  # legacy-only PYTHONPATH (no ``src``)
    class HlmHedgeValidationError(ValueError):
        pass

HEDGE_SCHEMA_VERSION = 1

HEDGE_ACTIONS = frozenset(
    {
        "main_long_open",
        "main_short_open",
        "hedge_open_50",
        "hedge_close_25",
        "hedge_close_rest",
        "re_hedge_50",
        "initial_long_tp",
        "initial_short_tp",
        "combined_tp",
        "emergency_exit",
    }
)

EXECUTION_STATUS_SIM_FILLED = "SIM_FILLED"

DIRECTION_DOWN = "down"  # price crosses from above (top → bottom)
DIRECTION_UP = "up"  # price crosses from below (bottom → top)

TRIGGER_DIRECTIONS = frozenset({DIRECTION_DOWN, DIRECTION_UP})

ACTIONS_REQUIRING_DIRECTION_CHOICE = frozenset({"hedge_close_25", "hedge_close_rest"})

DEFAULT_DIRECTION_BY_ACTION: dict[str, str] = {
    "hedge_open_50": DIRECTION_DOWN,
    "re_hedge_50": DIRECTION_DOWN,
    "initial_long_tp": DIRECTION_UP,
    "initial_short_tp": DIRECTION_DOWN,
    "combined_tp": DIRECTION_UP,
    "emergency_exit": DIRECTION_DOWN,
}

ACTION_DISPLAY: dict[str, dict[str, str]] = {
    "main_long_open": {"label": "LONG ENTRY", "color": "#2e7d32"},
    "main_short_open": {"label": "SHORT ENTRY", "color": "#c62828"},
    "hedge_open_50": {"label": "HEDGE OPEN 50%", "color": "#e53935"},
    "hedge_close_25": {"label": "HEDGE CLOSE 25%", "color": "#ff9800"},
    "hedge_close_rest": {"label": "HEDGE CLOSE REST", "color": "#43a047"},
    "re_hedge_50": {"label": "RE-HEDGE", "color": "#7e57c2"},
    "initial_long_tp": {"label": "INITIAL LONG TP", "color": "#1565c0"},
    "initial_short_tp": {"label": "INITIAL SHORT TP", "color": "#6a1b9a"},
    "combined_tp": {"label": "COMBINED TP", "color": "#9c27b0"},
    "emergency_exit": {"label": "EMERGENCY EXIT", "color": "#8b0000"},
}

EXECUTION_STATUS_DRAFT = "DRAFT"
EXECUTION_STATUS_ACTIVE = "ACTIVE"
EXECUTION_STATUS_REPLACING = "REPLACING"
EXECUTION_STATUS_FILLED = "FILLED"
EXECUTION_STATUS_ERROR = "ERROR"
EXECUTION_STATUS_RECOVERY = "RECOVERY REQUIRED"
EXECUTION_STATUSES_LINE_LIST = frozenset(
    {
        EXECUTION_STATUS_DRAFT,
        EXECUTION_STATUS_ACTIVE,
        EXECUTION_STATUS_REPLACING,
        EXECUTION_STATUS_FILLED,
        EXECUTION_STATUS_ERROR,
        EXECUTION_STATUS_RECOVERY,
        EXECUTION_STATUS_SIM_FILLED,
        "PREPARED_SIM",
        "REARMED",
    }
)


def default_trigger_direction(action: str, explicit: str | None) -> str:
    if action in ACTIONS_REQUIRING_DIRECTION_CHOICE:
        if explicit not in TRIGGER_DIRECTIONS:
            raise HlmHedgeValidationError(
                "trigger_direction required for hedge_close_25 and hedge_close_rest"
            )
        return str(explicit)
    if action in ("hedge_open_50", "re_hedge_50") and explicit in TRIGGER_DIRECTIONS:
        return str(explicit)
    return DEFAULT_DIRECTION_BY_ACTION.get(action, DIRECTION_DOWN)


def validate_hedge_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(meta, dict):
        raise HlmHedgeValidationError("metadata must be a dict")
    action = str(meta.get("hedge_action") or "").strip()
    if action not in HEDGE_ACTIONS:
        raise HlmHedgeValidationError(f"unknown hedge_action: {action!r}")
    direction = str(meta.get("trigger_direction") or "").strip()
    if direction not in TRIGGER_DIRECTIONS:
        raise HlmHedgeValidationError(f"invalid trigger_direction: {direction!r}")
    armed = meta.get("armed")
    if armed is not False:
        raise HlmHedgeValidationError("armed must be false in preview phase")
    status = str(meta.get("execution_status") or "").strip()
    if status != EXECUTION_STATUS_DRAFT:
        raise HlmHedgeValidationError("execution_status must be DRAFT")
    ver = int(meta.get("hedge_schema_version", 0))
    if ver != HEDGE_SCHEMA_VERSION:
        raise HlmHedgeValidationError("hedge_schema_version mismatch")
    setup = str(meta.get("hedge_setup_id") or "").strip()
    if not setup:
        raise HlmHedgeValidationError("hedge_setup_id required")
    out = {
        "hedge_schema_version": HEDGE_SCHEMA_VERSION,
        "hedge_setup_id": setup,
        "hedge_action": action,
        "trigger_direction": direction,
        "armed": False,
        "execution_status": EXECUTION_STATUS_DRAFT,
        "owner": str(meta.get("owner") or "HLM_SIM"),
    }
    return out


def build_hedge_metadata(
    *,
    hedge_setup_id: str,
    hedge_action: str,
    trigger_direction: str | None = None,
    preserve: dict[str, Any] | None = None,
) -> dict[str, Any]:
    action = str(hedge_action or "").strip()
    if action not in HEDGE_ACTIONS:
        raise HlmHedgeValidationError(f"unknown hedge_action: {action!r}")
    direction = default_trigger_direction(action, trigger_direction)
    base = dict(preserve or {})
    base.update(
        {
            "hedge_schema_version": HEDGE_SCHEMA_VERSION,
            "hedge_setup_id": str(hedge_setup_id),
            "hedge_action": action,
            "trigger_direction": direction,
            "armed": False,
            "execution_status": EXECUTION_STATUS_DRAFT,
        }
    )
    if action in ("hedge_close_25", "re_hedge_50"):
        base["hlm_repeat_pair"] = True
    base["owner"] = "HLM_SIM"
    out = validate_hedge_metadata(base)
    out["owner"] = "HLM_SIM"
    return out


def is_hedge_hline_metadata(meta: dict[str, Any] | None) -> bool:
    if not meta or not isinstance(meta, dict):
        return False
    return str(meta.get("hedge_action") or "") in HEDGE_ACTIONS


def strip_hedge_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    out = dict(meta or {})
    for key in list(out.keys()):
        if key.startswith("hedge_") or key == "hlm_pre_style":
            del out[key]
    return out


def hedge_tag_text(meta: dict[str, Any]) -> str:
    action = str(meta.get("hedge_action") or "")
    spec = ACTION_DISPLAY.get(action)
    if not spec:
        return action
    direction = str(meta.get("trigger_direction") or DIRECTION_DOWN)
    arrow = "↑" if direction == DIRECTION_UP else "↓"
    return f"{spec['label']} {arrow}"


def patch_hlm_overlay_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return payload
    meta = payload.get("metadata") or {}
    if payload.get("type") != "line" or payload.get("kind") != "horizontal":
        return payload
    if not is_hedge_hline_metadata(meta):
        return payload
    action = str(meta.get("hedge_action"))
    spec = ACTION_DISPLAY.get(action)
    if not spec:
        return payload
    out = dict(payload)
    price = out.get("price")
    tag = hedge_tag_text(meta)
    out["hlm_tag_text"] = tag
    out["label_text"] = tag
    if price is not None:
        out["axis_price_label"] = f"{price:g}"
    style = dict(out.get("style") or {})
    style["color"] = spec["color"]
    style["width"] = max(2.0, float(style.get("width") or 1))
    out["style"] = style
    out["metadata"] = dict(meta)
    return out


def action_menu_label(action: str) -> str:
    spec = ACTION_DISPLAY.get(action)
    return spec["label"] if spec else action


def direction_label(direction: str) -> str:
    if direction == DIRECTION_DOWN:
        return "von oben nach unten"
    if direction == DIRECTION_UP:
        return "von unten nach oben"
    return direction