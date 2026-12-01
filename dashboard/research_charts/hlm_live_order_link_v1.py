"""HLM LIVE orderLinkId conventions — setup + live_line_ref + generation."""

from __future__ import annotations

from .hlm_order_ownership_v1 import HLM_SETUP_PREFIX, setup_order_link_id


def preparation_idempotency_key(
    *,
    live_setup_id: str,
    live_line_ref: str,
    revision: int,
    generation: int = 1,
) -> str:
    sid = live_setup_id.replace("-live", "")
    return f"{HLM_SETUP_PREFIX}:{sid}:prep:{live_line_ref}:r{revision}:g{generation}"


def hedge_line_order_link_id(
    live_setup_id: str,
    live_line_ref: str,
    *,
    generation: int = 1,
) -> str:
    sid = live_setup_id.replace("-live", "")
    tag = f"hline-{live_line_ref}-g{generation}"
    return setup_order_link_id(sid, tag)


def action_tag_for_link(hedge_action: str, trigger_direction: str) -> str:
    act = hedge_action.replace("_", "-")
    d = "dn" if trigger_direction == "down" else "up"
    return f"{act}-{d}"