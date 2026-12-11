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
    hedge_action: str | None = None,
) -> str:
    _WS_TAG = {
        "main_long_open": "main-long-open",
        "main_short_open": "main-short-open",
        "hedge_open_50": "hedge-open-50",
        "hedge_close_25": "hedge-close-25",
        "hedge_close_rest": "hedge-close-rest",
        "re_hedge_50": "re-hedge-50",
        "hedge_final_close": "hedge-final-close",
        "main_long_close": "main-long-close",
    }

    sid = live_setup_id.replace("-live", "")
    if live_line_ref == "live-entry":
        if hedge_action == "main_short_open":
            tag = "main-short-open"
        else:
            tag = "live-entry"
    elif hedge_action and hedge_action in _WS_TAG:
        tag = _WS_TAG[hedge_action]
    elif hedge_action:
        tag = str(hedge_action).replace("_", "-")
    else:
        tag = f"hline-{live_line_ref}-g{generation}"
    return setup_order_link_id(sid, tag, generation=generation)


def action_tag_for_link(hedge_action: str, trigger_direction: str) -> str:
    act = hedge_action.replace("_", "-")
    d = "dn" if trigger_direction == "down" else "up"
    return f"{act}-{d}"