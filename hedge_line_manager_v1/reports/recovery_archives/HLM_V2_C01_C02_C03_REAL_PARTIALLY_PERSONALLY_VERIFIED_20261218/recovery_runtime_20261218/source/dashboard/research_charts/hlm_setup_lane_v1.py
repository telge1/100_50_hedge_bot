"""SIM vs REAL chart drawing setup lane identities (HLM separation P1)."""

from __future__ import annotations

from typing import Any

from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER
from .hlm_hedge_schema_v1 import is_hedge_hline_metadata
from .hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP

LANE_SIM = "sim"
LANE_LIVE = "live"

_LEGACY_AMBIGUOUS = "ambiguous"


def normalize_registry_setup_id(raw: str) -> str:
    base = str(raw or "").strip()
    if base.endswith("-live"):
        base = base[: -len("-live")]
    if base.endswith("-manual-sim"):
        base = base[: -len("-manual-sim")]
    return base.strip()


def live_chart_setup_id(registry_base: str) -> str:
    reg = normalize_registry_setup_id(registry_base)
    if not reg:
        return ""
    if reg.endswith("-live"):
        return reg
    return f"{reg}-live"


def sim_chart_setup_id(registry_base: str) -> str:
    return normalize_registry_setup_id(registry_base)


def active_setup_id_for_sim_lane(symbol: str, *, registry_base: str | None = None) -> str:
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    base = sim_chart_setup_id(registry_base or setup_id_for_symbol(str(symbol or "").upper()) or "")
    return base


def active_setup_id_for_live_lane(preview: dict[str, Any] | None, *, symbol: str) -> str:
    if preview:
        live_sid = str(preview.get("live_setup_id") or "").strip()
        if live_sid.endswith("-live"):
            return live_sid
        hedge = str(preview.get("hedge_setup_id") or "").strip()
        if hedge.endswith("-live"):
            return hedge
        if hedge:
            return live_chart_setup_id(hedge)
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    reg = setup_id_for_symbol(str(symbol or "").upper())
    return live_chart_setup_id(reg) if reg else ""


def classify_drawing_lane(meta: dict[str, Any] | None) -> str:
    if not meta or not is_hedge_hline_metadata(meta):
        return _LEGACY_AMBIGUOUS
    owner = str(meta.get("owner") or "").strip()
    line_setup = str(meta.get("hedge_setup_id") or "").strip()
    if owner == HLM_SIM_OWNER:
        return LANE_SIM
    if owner in (HLM_LIVE_PREVIEW_OWNERSHIP, "HLM_LIVE_REAL", "HLM_REAL"):
        return LANE_LIVE
    if str(meta.get("ownership") or "").strip() == HLM_LIVE_PREVIEW_OWNERSHIP:
        return LANE_LIVE
    if line_setup.endswith("-live"):
        return LANE_LIVE
    from .hlm_hedge_service_v1 import is_protected_real_hedge_hline

    if is_protected_real_hedge_hline(meta):
        return LANE_LIVE
    if line_setup:
        return LANE_SIM
    return _LEGACY_AMBIGUOUS


def hedge_line_visible_for_active_setup(meta: dict[str, Any], *, active_setup_id: str | None) -> bool:
    """Filter hedge hlines by setup id and SIM/REAL lane (fail-closed on ambiguous for LIVE collect)."""
    from .hlm_hedge_service_v1 import is_protected_real_hedge_hline

    active = str(active_setup_id or "").strip()
    if not active:
        return True
    line_setup = str(meta.get("hedge_setup_id") or "").strip()
    lane = classify_drawing_lane(meta)
    active_is_live = active.endswith("-live")
    reg_active = normalize_registry_setup_id(active)

    if active_is_live:
        if lane == LANE_SIM:
            return False
        if lane == LANE_LIVE:
            if line_setup == active:
                return True
            if line_setup and normalize_registry_setup_id(line_setup) == reg_active:
                return True
            if not line_setup and is_protected_real_hedge_hline(meta):
                return True
            return False
        if is_protected_real_hedge_hline(meta):
            if line_setup and line_setup != active and not line_setup.endswith("-live"):
                return normalize_registry_setup_id(line_setup) == reg_active
            return True
        return False

    if lane == LANE_LIVE or is_protected_real_hedge_hline(meta):
        return False
    if not line_setup:
        return lane != LANE_LIVE
    return normalize_registry_setup_id(line_setup) == reg_active


def drawing_setup_matches_preview_lane(
    meta: dict[str, Any],
    preview: dict[str, Any],
    *,
    sim_drawing_id: str | None = None,
) -> bool:
    """True when drawing belongs to the LIVE preview lane for drag/rebind guards."""
    active = active_setup_id_for_live_lane(preview, symbol=str(preview.get("symbol") or ""))
    if not active:
        return True
    line_setup = str(meta.get("hedge_setup_id") or "").strip()
    lane = classify_drawing_lane(meta)
    if lane == LANE_SIM:
        bound = str(sim_drawing_id or "").strip()
        if bound:
            for row in preview.get("action_lines") or []:
                if isinstance(row, dict) and str(row.get("sim_drawing_id") or "") == bound:
                    return True
        return False
    if line_setup == active:
        return True
    reg = normalize_registry_setup_id(str(preview.get("hedge_setup_id") or ""))
    if line_setup and normalize_registry_setup_id(line_setup) == reg and lane == LANE_LIVE:
        return True
    if lane == LANE_LIVE and not line_setup:
        return True
    from .hlm_hedge_service_v1 import is_protected_real_hedge_hline

    return is_protected_real_hedge_hline(meta) and (
        not line_setup or normalize_registry_setup_id(line_setup) == reg
    )


def legacy_drawing_lane_policy_note() -> str:
    return (
        "Legacy hedge hlines without owner or hedge_setup_id remain visible only for SIM lane "
        "list/collect when active_setup_id is the registry id; LIVE collect excludes ambiguous "
        "lines unless they carry REAL exchange binding metadata. New assignments must use "
        "SIM (default assign) or LIVE (assign with drawing_lane=live)."
    )