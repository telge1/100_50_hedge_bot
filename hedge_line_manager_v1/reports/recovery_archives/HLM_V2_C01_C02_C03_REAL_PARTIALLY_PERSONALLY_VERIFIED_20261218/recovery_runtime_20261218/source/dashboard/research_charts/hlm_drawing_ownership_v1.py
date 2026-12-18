"""Server-side ownership for HLM-SIM vs MLB/MSB drawings (integration P3)."""

from __future__ import annotations

from typing import Any

HLM_SIM_OWNER = "HLM_SIM"


def metadata_from_body(body: dict[str, Any] | None) -> dict[str, Any]:
    if not body or not isinstance(body, dict):
        return {}
    meta = body.get("metadata")
    if isinstance(meta, dict):
        return meta
    payload = body.get("payload")
    if isinstance(payload, dict):
        m = payload.get("metadata")
        if isinstance(m, dict):
            return m
    return {}


def is_hlm_sim_metadata(meta: dict[str, Any] | None) -> bool:
    if not meta or not isinstance(meta, dict):
        return False
    if str(meta.get("owner") or "").strip() == HLM_SIM_OWNER:
        return True
    action = str(meta.get("hedge_action") or "").strip()
    if action:
        return True
    if meta.get("hlm_exit_kind"):
        return True
    if str(meta.get("source") or "").strip().upper() == "HLM":
        return True
    return False


def drawing_blocks_mlb_exchange_sync(body: dict[str, Any] | None) -> bool:
    """True → MLB drag sync must not run (HLM-SIM or ambiguous → fail closed for exchange)."""
    meta = metadata_from_body(body)
    if not meta:
        return False
    return is_hlm_sim_metadata(meta)


def assert_hlm_sim_owned_metadata(meta: dict[str, Any] | None) -> None:
    if not is_hlm_sim_metadata(meta):
        raise ValueError("drawing is not HLM-SIM owned")