"""Wire WS order authority into owned sessions and order_map (direction-neutral)."""

from __future__ import annotations

import re
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_pending_entry_v1 import hlm_symbol_session_owned
from .hlm_order_authority_v1 import (
    ingest_ws_order_row,
    observation_lifecycle_evidence,
)
from .hlm_order_ownership_v1 import order_belongs_to_setup, resolve_tag_for_order_link
from .hlm_worker_ownership_v1 import (
    canonical_action_from_session_row,
    find_session_order_id_bindings,
    infer_native_initial_long_tp_order_binding,
    resolve_action_for_link,
)
from .hlm_setup_actions_v1 import MAIN_LONG_CLOSE

_UNRESOLVED = "unresolved"
_OWNED = "owned"
_FOREIGN = "foreign_generation"


def _base_setup_id(live_setup_id: str) -> str:
    sid = str(live_setup_id or "")
    return sid.replace("-live", "") if sid.endswith("-live") else sid


def _link_generation_suffix(order_link_id: str) -> int | None:
    m = re.search(r":g(\d+)$", str(order_link_id or ""), re.I)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def resolve_order_ownership(
    observation: dict[str, Any],
    *,
    session_doc: dict[str, Any],
) -> dict[str, Any]:
    """Ownership verdict — does not equate link generation suffix with trade_generation."""
    sym = str(session_doc.get("symbol") or observation.get("symbol") or "").upper()
    live_sid = str(session_doc.get("live_setup_id") or "")
    base = _base_setup_id(live_sid)
    link = str(observation.get("order_link_id") or "")
    oid = str(observation.get("order_id") or "")
    if not hlm_symbol_session_owned(session_doc):
        return {"ownership": _UNRESOLVED, "reason": "session_not_owned", "symbol": sym}
    if link and not order_belongs_to_setup(link, base):
        return {"ownership": _FOREIGN, "reason": "foreign_setup", "symbol": sym, "order_id": oid}
    action = resolve_action_for_link(link, base) if link else None
    live_line_ref = None
    omap = session_doc.get("order_map") or {}
    if isinstance(omap, dict):
        for ref, mapped in omap.items():
            if not isinstance(mapped, dict):
                continue
            if link and str(mapped.get("order_link_id") or "") == link:
                live_line_ref = ref
                action = action or canonical_action_from_session_row(live_line_ref=str(ref), row=mapped)
                break
    if oid:
        for binding in find_session_order_id_bindings(session_doc, oid):
            if live_line_ref is None:
                live_line_ref = binding.get("live_line_ref")
            action = action or binding.get("action")
            if live_line_ref and action:
                break
    if not link and not live_line_ref:
        if oid and not action:
            inferred = infer_native_initial_long_tp_order_binding(
                session_doc,
                order_id=oid,
                position_idx=observation.get("position_idx"),
                side=str(observation.get("side") or ""),
            )
            if inferred is not None:
                action = inferred.get("action")
                live_line_ref = inferred.get("live_line_ref")
        if oid and action and not live_line_ref:
            bindings = find_session_order_id_bindings(session_doc, oid)
            if len(bindings) == 1:
                live_line_ref = bindings[0].get("live_line_ref")
        if not action:
            return {"ownership": _UNRESOLVED, "reason": "no_link_or_binding", "order_id": oid, "symbol": sym}
        if not live_line_ref and action == MAIN_LONG_CLOSE:
            live_line_ref = "long_tp"
    entry_link_gen = session_doc.get("entry_order_link_generation")
    link_gen = _link_generation_suffix(link)
    if link_gen is not None and entry_link_gen is not None:
        try:
            if int(entry_link_gen) != int(link_gen) and action in (None, "MAIN_LONG_OPEN"):
                tag = resolve_tag_for_order_link(base, link)
                if tag in ("main-long-open", "live-entry"):
                    return {
                        "ownership": _FOREIGN,
                        "reason": "entry_link_generation_mismatch",
                        "order_id": oid,
                        "order_link_id": link,
                        "entry_order_link_generation": entry_link_gen,
                        "link_generation_suffix": link_gen,
                    }
        except (TypeError, ValueError):
            pass
    tg = session_doc.get("trade_generation")
    if link and not order_belongs_to_setup(link, base):
        return {"ownership": _FOREIGN, "reason": "setup_mismatch", "order_id": oid}
    return {
        "ownership": _OWNED,
        "symbol": sym,
        "live_setup_id": live_sid,
        "base_setup_id": base,
        "order_id": oid,
        "order_link_id": link,
        "live_line_ref": live_line_ref,
        "action": action,
        "trade_generation": tg,
    }


def _apply_amend_evidence(mapped: dict[str, Any], observation: dict[str, Any]) -> bool:
    trig = observation.get("trigger_price")
    if not trig:
        return False
    prev_ms = int(mapped.get("confirmed_trigger_updated_ms") or 0)
    new_ms = int(observation.get("updated_time_ms") or 0)
    if prev_ms and new_ms and new_ms < prev_ms:
        return False
    if str(mapped.get("confirmed_trigger_price") or "") == str(trig):
        return False
    mapped["confirmed_trigger_price"] = str(trig)
    mapped["confirmed_trigger_updated_ms"] = new_ms
    mapped["exchange_status"] = observation.get("order_status")
    return True


def apply_owned_order_to_session(
    session_doc: dict[str, Any],
    *,
    observation: dict[str, Any],
    ownership: dict[str, Any],
) -> dict[str, Any]:
    """Patch session order_map / order_authority slice (no synthetic fills)."""
    if ownership.get("ownership") != _OWNED:
        return {"ok": False, "skipped": ownership.get("reason")}
    omap = dict(session_doc.get("order_map") or {})
    ref = ownership.get("live_line_ref")
    link = str(ownership.get("order_link_id") or observation.get("order_link_id") or "")
    oid = str(observation.get("order_id") or "")
    if not ref and link:
        for candidate_ref, mapped in omap.items():
            if not isinstance(mapped, dict):
                continue
            if str(mapped.get("order_link_id") or "") == link:
                ref = candidate_ref
                break
        if not ref and ownership.get("action") == "MAIN_LONG_OPEN":
            ref = LIVE_ENTRY_REF
    amended = False
    if ref == "long_tp" or (not ref and ownership.get("action") == MAIN_LONG_CLOSE):
        legs = dict(session_doc.get("exit_legs") or {})
        lt = dict(legs.get("long_tp") or {})
        if oid and not lt.get("order_id"):
            lt["order_id"] = oid
            legs["long_tp"] = lt
            session_doc["exit_legs"] = legs
            if not session_doc.get("initial_long_tp_order_id"):
                session_doc["initial_long_tp_order_id"] = oid
        ref = ref or "long_tp"
    if ref and ref != "long_tp":
        row = dict(omap.get(ref) or {})
        if link and not row.get("order_link_id"):
            row["order_link_id"] = link
        if oid and not row.get("order_id"):
            row["order_id"] = oid
        row["exchange_status"] = observation.get("order_status")
        row["ws_cum_exec_qty"] = observation.get("cum_exec_qty")
        row["ws_leaves_qty"] = observation.get("leaves_qty")
        row["ws_updated_time_ms"] = observation.get("updated_time_ms")
        amended = _apply_amend_evidence(row, observation)
        omap[ref] = row
        session_doc["order_map"] = omap
    oa = dict(session_doc.get("order_authority") or {})
    by_id = dict(oa.get("by_order_id") or {})
    by_id[oid] = {
        **observation_lifecycle_evidence(observation),
        "ownership": ownership.get("ownership"),
        "live_line_ref": ref,
        "action": ownership.get("action"),
    }
    oa["by_order_id"] = by_id
    oa["last_ws_updated_ms"] = max(int(oa.get("last_ws_updated_ms") or 0), int(observation.get("updated_time_ms") or 0))
    session_doc["order_authority"] = oa
    exchange_lifecycle: dict[str, Any] = {"ok": False, "skipped": "not_attempted"}
    try:
        from .hlm_order_exchange_lifecycle_integration_v1 import apply_owned_order_exchange_lifecycle

        exchange_lifecycle = apply_owned_order_exchange_lifecycle(
            session_doc,
            ownership=ownership,
            observation=observation,
            duplicate_filled_message=bool(observation.get("duplicate_filled_message")),
        )
    except Exception:
        pass
    try:
        from .hlm_live_flat_position_reconcile_v1 import sanitize_obsolete_terminal_metadata_on_active_entry

        sanitize_obsolete_terminal_metadata_on_active_entry(session_doc)
    except Exception:
        pass
    return {
        "ok": True,
        "live_line_ref": ref,
        "amend_applied": amended if ref else False,
        "exchange_lifecycle": exchange_lifecycle,
    }


def ingest_ws_order_message_for_sessions(
    message: dict[str, Any],
    *,
    connection_epoch: int | None = None,
) -> list[dict[str, Any]]:
    import time

    from .hlm_autonomous_session_scan_v1 import iter_owned_real_sessions

    rows = message.get("data") or []
    if isinstance(rows, dict):
        rows = [rows]
    results: list[dict[str, Any]] = []
    recv = time.time()
    sessions_by_sym: dict[str, list[dict[str, Any]]] = {}
    for sym, _sid, doc in iter_owned_real_sessions():
        sessions_by_sym.setdefault(sym.upper(), []).append(doc)
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        ing = ingest_ws_order_row(raw, connection_epoch=connection_epoch, received_timestamp=recv)
        if not ing.get("ok"):
            results.append(ing)
            continue
        obs = dict(ing.get("observation") or {})
        if ing.get("duplicate_filled_message"):
            obs["duplicate_filled_message"] = True
        sym = str(obs.get("symbol") or "").upper()
        for sess in sessions_by_sym.get(sym, []):
            own = resolve_order_ownership(obs, session_doc=sess)
            applied = apply_owned_order_to_session(sess, observation=obs, ownership=own)
            try:
                from .hlm_execution_trace_obs_v1 import (
                    REASON_OWNERSHIP_UNRESOLVED,
                    REASON_UNOWNED,
                    emit_debug_event,
                    emit_processing_outcome,
                )

                emit_debug_event(
                    "order_authority_decision",
                    payload={
                        "phase": "ownership",
                        "ownership": own.get("ownership"),
                        "ownership_reason": own.get("reason"),
                        "action": own.get("action"),
                        "live_line_ref": own.get("live_line_ref"),
                        "order_id": obs.get("order_id"),
                        "order_link_id": obs.get("order_link_id"),
                        "session_patch_ok": applied.get("ok"),
                        "amend_applied": applied.get("amend_applied"),
                        "trade_generation": own.get("trade_generation"),
                        "entry_order_link_generation": sess.get("entry_order_link_generation"),
                    },
                    symbol=sym,
                    live_setup_id=str(sess.get("live_setup_id") or "") or None,
                )
                if own.get("ownership") == "unresolved":
                    emit_processing_outcome(
                        reason=REASON_OWNERSHIP_UNRESOLVED,
                        payload={"reason": own.get("reason")},
                        symbol=sym,
                        live_setup_id=str(sess.get("live_setup_id") or "") or None,
                    )
                elif own.get("ownership") == "foreign_generation":
                    emit_processing_outcome(
                        reason=REASON_UNOWNED,
                        payload={"reason": own.get("reason")},
                        symbol=sym,
                    )
            except Exception:
                pass
            results.append(
                {
                    "symbol": sym,
                    "order_id": obs.get("order_id"),
                    "ownership": own.get("ownership"),
                    "ownership_reason": own.get("reason"),
                    "action": own.get("action"),
                    "observation": dict(obs),
                    "lifecycle": observation_lifecycle_evidence(obs),
                    "session_patch": applied,
                    "duplicate_filled_message": ing.get("duplicate_filled_message"),
                }
            )
    return results