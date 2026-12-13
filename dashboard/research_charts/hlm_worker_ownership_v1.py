"""Map WS orderLinkId / exchange orderId to setup + ledger action (unknown → quarantine)."""

from __future__ import annotations

import re
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_logical_order_link_v1 import LOGICAL_IDENTITIES_KEY
from .hlm_order_ownership_v1 import (
    HLM_SETUP_PREFIX,
    is_compact_hlm_order_link,
    order_belongs_to_setup,
    resolve_tag_for_order_link,
    setup_key_digest,
)
from .hlm_setup_actions_v1 import (
    ALL_ACTIONS,
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
)

_TAG_ACTION: dict[str, str] = {
    "main-long-open": MAIN_LONG_OPEN,
    "main-short-open": MAIN_SHORT_OPEN,
    "live-entry": MAIN_LONG_OPEN,
    "hedge-open-50": HEDGE_OPEN_50,
    "hedge-close-25": HEDGE_CLOSE_25,
    "hedge-close-rest": HEDGE_CLOSE_REST,
    "re-hedge-50": RE_HEDGE_50,
    "main-long-close": MAIN_LONG_CLOSE,
    "hedge-final-close": HEDGE_FINAL_CLOSE,
    "long-tp": MAIN_LONG_CLOSE,
    "short-sl": HEDGE_FINAL_CLOSE,
}

_HEDGE_ACTION_CANONICAL: dict[str, str] = {
    "main_long_open": MAIN_LONG_OPEN,
    "main_short_open": MAIN_SHORT_OPEN,
    "hedge_open_50": HEDGE_OPEN_50,
    "hedge_close_25": HEDGE_CLOSE_25,
    "hedge_close_rest": HEDGE_CLOSE_REST,
    "re_hedge_50": RE_HEDGE_50,
    "main_long_close": MAIN_LONG_CLOSE,
    "hedge_final_close": HEDGE_FINAL_CLOSE,
}

_LIFECYCLE_ORDER_FIELDS: tuple[tuple[str, str], ...] = (
    ("hedge_order_id", HEDGE_OPEN_50),
    ("rehedge_order_id", RE_HEDGE_50),
    ("close_rest_order_id", HEDGE_CLOSE_REST),
)

_LIFECYCLE_ORDER_TRADE_GEN_FIELDS: tuple[tuple[str, str], ...] = (
    ("hedge_order_id", "confirmed_hedge_entry_trade_generation"),
    ("rehedge_order_id", "rehedge_trade_generation"),
    ("close_rest_order_id", "close_rest_trade_generation"),
)


def parse_setup_link(order_link_id: str) -> tuple[str | None, str | None]:
    link = str(order_link_id or "").strip()
    if link.startswith(HLM_SETUP_PREFIX + ":"):
        m = re.match(rf"^{re.escape(HLM_SETUP_PREFIX)}:([^:]+):(.+)$", link)
        if m:
            return m.group(1), m.group(2)
        return None, None
    if is_compact_hlm_order_link(link):
        parts = link.split(":")
        if len(parts) >= 3:
            return parts[1], None
    return None, None


def resolve_action_for_link(order_link_id: str, setup_id: str | None) -> str | None:
    if setup_id and not order_belongs_to_setup(order_link_id, setup_id):
        return None
    tag = resolve_tag_for_order_link(str(setup_id or ""), order_link_id)
    if not tag:
        _, legacy_tag = parse_setup_link(order_link_id)
        tag = legacy_tag
    if not tag:
        return None
    action = _TAG_ACTION.get(tag.lower().replace("_", "-"))
    if action and action in ALL_ACTIONS:
        return action
    return None


def _base_setup_id(setup: str) -> str:
    sid = str(setup or "")
    return sid.replace("-live", "") if sid.endswith("-live") else sid


def canonical_action_from_session_row(
    *,
    live_line_ref: str,
    row: dict[str, Any],
) -> str | None:
    if live_line_ref == LIVE_ENTRY_REF:
        return MAIN_LONG_OPEN
    ha = str(row.get("hedge_action") or "").strip().lower()
    if ha:
        action = _HEDGE_ACTION_CANONICAL.get(ha.replace("-", "_"))
        if action and action in ALL_ACTIONS:
            return action
    return None


def _session_trade_generation(session_doc: dict[str, Any] | None) -> int | None:
    try:
        tg = (session_doc or {}).get("trade_generation")
        return int(tg) if tg is not None else None
    except (TypeError, ValueError):
        return None


def _order_id_archived_in_terminal_records(session_doc: dict[str, Any], order_id: str) -> bool:
    oid = str(order_id or "").strip()
    if not oid:
        return False
    for key in ("terminal_hedge_records", "terminal_entry_records"):
        for row in (session_doc or {}).get(key) or []:
            if not isinstance(row, dict):
                continue
            for field in ("hedge_order_id", "order_id", "close_rest_order_id", "rehedge_order_id"):
                if str(row.get(field) or "").strip() == oid:
                    return True
    return False


def _order_id_binding_trade_generation(
    session_doc: dict[str, Any],
    binding: dict[str, Any],
) -> int | None:
    sess_tg = _session_trade_generation(session_doc)
    if binding.get("source", "").startswith("exit_legs."):
        leg_row = binding.get("row") if isinstance(binding.get("row"), dict) else {}
        try:
            leg_tg = leg_row.get("trade_generation")
            if leg_tg is not None:
                return int(leg_tg)
        except (TypeError, ValueError):
            pass
        return sess_tg
    if binding.get("source", "").startswith("hedge_lifecycle."):
        lc = (session_doc or {}).get("hedge_lifecycle_p1hfg") or {}
        for order_field, gen_field in _LIFECYCLE_ORDER_TRADE_GEN_FIELDS:
            if str(lc.get(order_field) or "").strip() == str(binding.get("order_id") or ""):
                try:
                    return int(lc.get(gen_field) or sess_tg or 0)
                except (TypeError, ValueError):
                    return sess_tg
        if sess_tg is not None and binding.get("action") == HEDGE_OPEN_50:
            try:
                return int(lc.get("confirmed_hedge_entry_trade_generation") or sess_tg)
            except (TypeError, ValueError):
                return sess_tg
        return sess_tg
    ref = str(binding.get("live_line_ref") or "").strip()
    if ref:
        ident = dict((session_doc or {}).get(LOGICAL_IDENTITIES_KEY) or {}).get(ref) or {}
        try:
            bind_tg = ident.get("trade_generation")
            if bind_tg is not None:
                return int(bind_tg)
        except (TypeError, ValueError):
            pass
    return sess_tg


def _order_id_binding_current_trade_generation(
    session_doc: dict[str, Any] | None,
    binding: dict[str, Any],
    *,
    order_id: str,
) -> str | None:
    """Return quarantine reason when binding is not scoped to the active trade_generation."""
    if not session_doc:
        return None
    sess_tg = _session_trade_generation(session_doc)
    if sess_tg is None:
        return None
    if _order_id_archived_in_terminal_records(session_doc, order_id):
        return "stale_order_id_terminal_archive"
    bind_tg = _order_id_binding_trade_generation(session_doc, binding)
    if bind_tg is not None and int(bind_tg) != int(sess_tg):
        return "stale_order_id_trade_generation"
    return None


def infer_native_initial_long_tp_order_binding(
    session_doc: dict[str, Any] | None,
    *,
    order_id: str,
    position_idx: int | None = None,
    side: str | None = None,
) -> dict[str, Any] | None:
    """Session-scoped native full LONG TP (trading-stop) when orderLinkId is empty."""
    oid = str(order_id or "").strip()
    if not oid or not session_doc:
        return None
    legs = session_doc.get("exit_legs") or {}
    if not isinstance(legs, dict):
        return None
    lt = legs.get("long_tp")
    if not isinstance(lt, dict):
        return None
    if str(lt.get("exit_phase_owner") or "") != "initial":
        return None
    if not (lt.get("exchange_confirmed_price") or lt.get("confirmed_price")):
        return None
    sess_tg = _session_trade_generation(session_doc)
    leg_tg = lt.get("trade_generation")
    if sess_tg is not None and leg_tg is not None:
        try:
            if int(sess_tg) != int(leg_tg):
                return None
        except (TypeError, ValueError):
            return None
    if position_idx is not None and int(position_idx) != 1:
        return None
    side_u = str(side or "").strip().capitalize()
    if side_u and side_u != "Sell":
        return None
    return {
        "live_line_ref": "long_tp",
        "action": MAIN_LONG_CLOSE,
        "order_link_id": None,
        "order_id": oid,
        "row": lt,
        "source": "exit_legs.long_tp.native_inference",
    }


def find_session_order_id_bindings(
    session_doc: dict[str, Any],
    order_id: str,
) -> list[dict[str, Any]]:
    """All unambiguous session bindings for an exchange orderId (no fabrication)."""
    oid = str(order_id or "").strip()
    if not oid:
        return []
    out: list[dict[str, Any]] = []
    omap = session_doc.get("order_map") or {}
    if isinstance(omap, dict):
        for ref, mapped in omap.items():
            if not isinstance(mapped, dict):
                continue
            if str(mapped.get("order_id") or "").strip() == oid:
                action = canonical_action_from_session_row(live_line_ref=str(ref), row=mapped)
                if action:
                    out.append(
                        {
                            "live_line_ref": str(ref),
                            "action": action,
                            "order_link_id": str(mapped.get("order_link_id") or "").strip() or None,
                            "order_id": oid,
                            "row": mapped,
                            "source": "order_map",
                        }
                    )
    lc = session_doc.get("hedge_lifecycle_p1hfg") or {}
    if isinstance(lc, dict):
        for field, action in _LIFECYCLE_ORDER_FIELDS:
            if str(lc.get(field) or "").strip() == oid:
                out.append(
                    {
                        "live_line_ref": None,
                        "action": action,
                        "order_link_id": None,
                        "order_id": oid,
                        "row": lc,
                        "source": f"hedge_lifecycle.{field}",
                    }
                )
    top_tp_oid = str(session_doc.get("initial_long_tp_order_id") or "").strip()
    if top_tp_oid == oid:
        out.append(
            {
                "live_line_ref": "long_tp",
                "action": MAIN_LONG_CLOSE,
                "order_link_id": None,
                "order_id": oid,
                "row": {},
                "source": "initial_long_tp_order_id",
            }
        )
    legs = session_doc.get("exit_legs") or {}
    if isinstance(legs, dict):
        for leg_name, action in (("long_tp", MAIN_LONG_CLOSE), ("initial_long_tp", MAIN_LONG_CLOSE)):
            leg_row = legs.get(leg_name)
            if not isinstance(leg_row, dict):
                continue
            leg_oid = str(leg_row.get("order_id") or "").strip()
            if leg_oid != oid:
                continue
            out.append(
                {
                    "live_line_ref": leg_name,
                    "action": action,
                    "order_link_id": None,
                    "order_id": oid,
                    "row": leg_row,
                    "source": f"exit_legs.{leg_name}",
                }
            )
    return out


def _validate_execution_semantics(
    *,
    action: str,
    position_idx: int | None,
    side: str,
) -> str | None:
    """Return quarantine reason when optional WS fields contradict the owned action."""
    if position_idx is None:
        return None
    side_u = str(side or "").strip().capitalize()
    idx = int(position_idx)
    expected: tuple[int, str] | None = None
    if action == MAIN_LONG_OPEN:
        expected = (1, "Buy")
    elif action == MAIN_SHORT_OPEN:
        expected = (2, "Sell")
    elif action in (HEDGE_OPEN_50, RE_HEDGE_50):
        expected = (2, "Sell")
    elif action in (HEDGE_CLOSE_25, HEDGE_CLOSE_REST, HEDGE_FINAL_CLOSE):
        expected = (2, "Buy")
    elif action == MAIN_LONG_CLOSE:
        expected = (1, "Sell")
    if expected is None:
        return None
    exp_idx, exp_side = expected
    if idx != exp_idx:
        return "execution_position_idx_mismatch"
    if side_u and side_u != exp_side:
        return "execution_side_mismatch"
    return None


def _classify_by_parseable_order_link(
    *,
    order_link_id: str,
    symbol: str,
    setup: str,
) -> dict[str, Any]:
    sym = symbol.upper()
    sid, tag = parse_setup_link(order_link_id)
    if not sid:
        return {"ownership": "quarantine", "reason": "unknown_order_link", "symbol": sym}
    base = _base_setup_id(setup)
    if is_compact_hlm_order_link(order_link_id):
        if setup_key_digest(base) != sid:
            return {"ownership": "quarantine", "reason": "setup_mismatch", "symbol": sym, "setup_id": sid}
    elif sid != base and sid != setup:
        return {"ownership": "quarantine", "reason": "setup_mismatch", "symbol": sym, "setup_id": sid}
    action = resolve_action_for_link(order_link_id, base)
    resolved_tag = resolve_tag_for_order_link(base, order_link_id) or tag
    if not action:
        return {
            "ownership": "quarantine",
            "reason": "unknown_tag",
            "symbol": sym,
            "setup_id": sid,
            "tag": resolved_tag,
        }
    return {
        "ownership": "accepted",
        "setup_id": setup,
        "action": action,
        "tag": resolved_tag,
        "symbol": sym,
        "resolution": "order_link_id",
    }


def _classify_by_session_order_id(
    *,
    order_id: str,
    symbol: str,
    setup: str,
    session_doc: dict[str, Any],
    order_link_id: str,
    position_idx: int | None,
    side: str,
) -> dict[str, Any]:
    sym = symbol.upper()
    bindings = find_session_order_id_bindings(session_doc, order_id)
    if not bindings:
        inferred = infer_native_initial_long_tp_order_binding(
            session_doc,
            order_id=order_id,
            position_idx=position_idx,
            side=side,
        )
        if inferred is not None:
            bindings = [inferred]
    if not bindings:
        return {"ownership": "quarantine", "reason": "unknown_order_id", "symbol": sym, "order_id": order_id}
    actions = {b["action"] for b in bindings}
    refs = {b.get("live_line_ref") for b in bindings}
    if len(actions) > 1 or len(refs) > 1:
        return {
            "ownership": "quarantine",
            "reason": "ambiguous_order_id_binding",
            "symbol": sym,
            "order_id": order_id,
            "bindings": len(bindings),
        }
    binding = bindings[0]
    stale_gen = _order_id_binding_current_trade_generation(
        session_doc, binding, order_id=order_id
    )
    if stale_gen:
        return {
            "ownership": "quarantine",
            "reason": stale_gen,
            "symbol": sym,
            "order_id": order_id,
            "binding_source": binding.get("source"),
        }
    link = str(order_link_id or "").strip()
    mapped_link = binding.get("order_link_id")
    if link and mapped_link and link != mapped_link:
        return {
            "ownership": "quarantine",
            "reason": "contradictory_order_identity",
            "symbol": sym,
            "order_id": order_id,
            "order_link_id": link,
            "mapped_order_link_id": mapped_link,
        }
    if link:
        sid, _ = parse_setup_link(link)
        if sid:
            base = _base_setup_id(setup)
            link_owner = _classify_by_parseable_order_link(order_link_id=link, symbol=sym, setup=setup)
            if link_owner.get("ownership") == "accepted":
                if link_owner.get("action") != binding["action"]:
                    return {
                        "ownership": "quarantine",
                        "reason": "contradictory_order_identity",
                        "symbol": sym,
                        "order_id": order_id,
                        "order_link_id": link,
                        "link_action": link_owner.get("action"),
                        "bound_action": binding["action"],
                    }
            elif link_owner.get("reason") in ("setup_mismatch", "unknown_tag"):
                return link_owner
    action = str(binding["action"])
    sem_err = _validate_execution_semantics(action=action, position_idx=position_idx, side=side)
    if sem_err:
        return {
            "ownership": "quarantine",
            "reason": sem_err,
            "symbol": sym,
            "order_id": order_id,
            "action": action,
        }
    return {
        "ownership": "accepted",
        "setup_id": setup,
        "action": action,
        "symbol": sym,
        "live_line_ref": binding.get("live_line_ref"),
        "order_id": order_id,
        "resolution": "order_id",
        "binding_source": binding.get("source"),
    }


def classify_event_ownership(
    *,
    order_link_id: str,
    symbol: str,
    active_setups: dict[str, str],
    order_id: str | None = None,
    session_doc: dict[str, Any] | None = None,
    position_idx: int | None = None,
    side: str | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    setup = active_setups.get(sym)
    link = str(order_link_id or "").strip()
    oid = str(order_id or "").strip()
    sid, _ = parse_setup_link(link)

    if sid and setup:
        link_owner = _classify_by_parseable_order_link(order_link_id=link, symbol=sym, setup=setup)
        if link_owner.get("ownership") == "accepted":
            if oid and session_doc is not None:
                bindings = find_session_order_id_bindings(session_doc, oid)
                if len(bindings) == 1:
                    bound = bindings[0]
                    if bound["action"] != link_owner["action"]:
                        return {
                            "ownership": "quarantine",
                            "reason": "contradictory_order_identity",
                            "symbol": sym,
                            "order_id": oid,
                            "order_link_id": link,
                            "link_action": link_owner.get("action"),
                            "bound_action": bound.get("action"),
                        }
                    mapped_link = bound.get("order_link_id")
                    if mapped_link and link and mapped_link != link:
                        return {
                            "ownership": "quarantine",
                            "reason": "contradictory_order_identity",
                            "symbol": sym,
                            "order_id": oid,
                            "order_link_id": link,
                        }
            sem_err = _validate_execution_semantics(
                action=str(link_owner["action"]),
                position_idx=position_idx,
                side=str(side or ""),
            )
            if sem_err:
                return {
                    "ownership": "quarantine",
                    "reason": sem_err,
                    "symbol": sym,
                    "action": link_owner.get("action"),
                }
            return link_owner
        if link_owner.get("reason") != "unknown_order_link":
            return link_owner

    if setup is None:
        if sid:
            return {"ownership": "quarantine", "reason": "no_active_setup", "symbol": sym, "setup_id": sid}
        return {"ownership": "quarantine", "reason": "no_active_setup", "symbol": sym}

    if not oid:
        return {"ownership": "quarantine", "reason": "unknown_order_link", "symbol": sym}

    doc = session_doc
    if doc is None:
        try:
            from .hlm_live_real_store_v1 import load_real_session

            live_sid = setup if str(setup).endswith("-live") else f"{setup}-live"
            doc = load_real_session(sym, live_sid) or {}
        except Exception:
            doc = {}
    return _classify_by_session_order_id(
        order_id=oid,
        symbol=sym,
        setup=setup,
        session_doc=doc,
        order_link_id=link,
        position_idx=position_idx,
        side=str(side or ""),
    )