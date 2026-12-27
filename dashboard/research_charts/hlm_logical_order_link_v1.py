"""Logical orderLinkId lifecycle per trade generation (create paths only — not native amend)."""

from __future__ import annotations

from typing import Any

from .hlm_live_order_link_v1 import hedge_line_order_link_id
from .hlm_order_ownership_v1 import compact_order_link_id

LOGICAL_IDENTITIES_KEY = "logical_order_identities"
OPENING_CONDITIONAL_ACTIONS = frozenset({"hedge_open_50", "re_hedge_50"})


def _trade_generation(session_doc: dict[str, Any] | None) -> int:
    try:
        return max(1, int((session_doc or {}).get("trade_generation") or 1))
    except (TypeError, ValueError):
        return 1


def _identity_row(session_doc: dict[str, Any] | None, live_line_ref: str) -> dict[str, Any]:
    ref = str(live_line_ref or "").strip()
    if not ref:
        return {}
    blob = dict((session_doc or {}).get(LOGICAL_IDENTITIES_KEY) or {})
    return dict(blob.get(ref) or {})


def resolve_order_link_generation(
    session_doc: dict[str, Any] | None,
    *,
    hedge_action: str,
    live_line_ref: str,
) -> int:
    """Stable generation for retries; new trade_generation mints new hedge-open identity."""
    action = str(hedge_action or "").strip()
    ref = str(live_line_ref or "").strip()
    row = _identity_row(session_doc, ref)
    stored_gen = None
    if row.get("order_link_generation") is not None:
        stored_gen = max(1, int(row["order_link_generation"]))
    else:
        omap = dict((session_doc or {}).get("order_map") or {})
        mapped = dict(omap.get(ref) or {})
        if mapped.get("generation") is not None:
            stored_gen = max(1, int(mapped["generation"]))

    tg = _trade_generation(session_doc)

    if action == "re_hedge_50":
        lc = (session_doc or {}).get("hedge_lifecycle_p1hfg") or {}
        try:
            cycle = int(lc.get("rehedge_cycle_gen") or 0)
        except (TypeError, ValueError):
            cycle = 0
        entry_gen = max(1, int((session_doc or {}).get("entry_order_link_generation") or tg))
        return max(1, stored_gen or 1, entry_gen + cycle)

    if stored_gen is not None:
        return stored_gen
    return tg


def build_hedge_action_order_link_id(
    *,
    live_setup_id: str,
    live_line_ref: str,
    hedge_action: str,
    session_doc: dict[str, Any] | None,
    order_link_generation: int | None = None,
) -> str:
    gen = order_link_generation
    if gen is None:
        gen = resolve_order_link_generation(session_doc, hedge_action=hedge_action, live_line_ref=live_line_ref)
    if hedge_action in OPENING_CONDITIONAL_ACTIONS:
        base = live_setup_id.replace("-live", "")
        tag = "hedge-open-50" if hedge_action == "hedge_open_50" else "re-hedge-50"
        return compact_order_link_id(base, tag, generation=gen)
    return hedge_line_order_link_id(
        live_setup_id, live_line_ref, generation=gen, hedge_action=hedge_action
    )


def persist_logical_order_identity(
    session_doc: dict[str, Any],
    *,
    live_line_ref: str,
    hedge_action: str,
    order_link_id: str,
    order_link_generation: int | None = None,
) -> None:
    ref = str(live_line_ref or "").strip()
    if not ref or not order_link_id:
        return
    gen = order_link_generation
    if gen is None:
        gen = resolve_order_link_generation(session_doc, hedge_action=hedge_action, live_line_ref=ref)
    blob = dict(session_doc.get(LOGICAL_IDENTITIES_KEY) or {})
    blob[ref] = {
        "hedge_action": str(hedge_action or ""),
        "order_link_id": str(order_link_id),
        "order_link_generation": int(gen),
        "trade_generation": _trade_generation(session_doc),
    }
    session_doc[LOGICAL_IDENTITIES_KEY] = blob


def bump_logical_order_link_generation(
    session_doc: dict[str, Any],
    *,
    live_line_ref: str,
    hedge_action: str,
    reason: str,
) -> int:
    """One explicit bump after confirmed historical collision (not random retry rotation)."""
    ref = str(live_line_ref or "").strip()
    current = resolve_order_link_generation(session_doc, hedge_action=hedge_action, live_line_ref=ref)
    bumped = current + 1
    blob = dict(session_doc.get(LOGICAL_IDENTITIES_KEY) or {})
    row = dict(blob.get(ref) or {})
    row.update(
        {
            "hedge_action": str(hedge_action or ""),
            "order_link_generation": bumped,
            "order_link_bump_reason": str(reason or "historical_link_collision"),
            "trade_generation": _trade_generation(session_doc),
        }
    )
    row.pop("order_link_id", None)
    blob[ref] = row
    session_doc[LOGICAL_IDENTITIES_KEY] = blob
    omap = dict(session_doc.get("order_map") or {})
    if ref in omap and not omap[ref].get("order_id"):
        omap.pop(ref, None)
        session_doc["order_map"] = omap
    return bumped


def apply_order_link_to_prepared_order(
    prep: dict[str, Any],
    *,
    live_setup_id: str,
    live_line_ref: str,
    hedge_action: str,
    session_doc: dict[str, Any] | None,
    order_link_generation: int | None = None,
) -> str:
    gen = order_link_generation
    if gen is None:
        gen = resolve_order_link_generation(
            session_doc,
            hedge_action=hedge_action,
            live_line_ref=live_line_ref,
        )
    link = build_hedge_action_order_link_id(
        live_setup_id=live_setup_id,
        live_line_ref=live_line_ref,
        hedge_action=hedge_action,
        session_doc=session_doc,
        order_link_generation=gen,
    )
    prep["order_link_id"] = link
    body = dict(prep.get("body") or {})
    if body:
        body["orderLinkId"] = link
        prep["body"] = body
    if session_doc is not None:
        persist_logical_order_identity(
            session_doc,
            live_line_ref=live_line_ref,
            hedge_action=hedge_action,
            order_link_id=link,
            order_link_generation=gen,
        )
    return link