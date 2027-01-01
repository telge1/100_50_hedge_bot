"""REAL hedge chart overlay exclusivity — SIM assign hlines must not steal drag from hedge_open_real."""

from __future__ import annotations

from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

_HEDGE_OPEN_ACTIONS = frozenset({"hedge_open_50", "re_hedge_50"})
_HEDGE_CLOSE_PARTIAL_TP_KIND = "hedge_close_25_real"
_RE_HEDGE_REAL_KIND = "re_hedge_real"


def _exit_kind(meta: dict[str, Any]) -> str:
    return str((meta or {}).get("hlm_exit_kind") or "")


def real_hedge_open_overlay_active(
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not session or not session.get("real_session_active"):
        return None
    live_ref: str | None = None
    mapped: dict[str, Any] | None = None
    for ref, row in (session.get("order_map") or {}).items():
        if ref == LIVE_ENTRY_REF:
            continue
        if not isinstance(row, dict):
            continue
        oid = str(row.get("order_id") or "")
        action = str(row.get("hedge_action") or "")
        kind = str(row.get("chart_kind") or "")
        if oid and (action in _HEDGE_OPEN_ACTIONS or kind == "hedge_open_real"):
            live_ref = str(ref)
            mapped = dict(row)
            break
    if not mapped or not str(mapped.get("order_id") or ""):
        lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
        hoid = str(lc.get("hedge_order_id") or "")
        if not hoid:
            return None
        mapped = {
            "order_id": hoid,
            "order_link_id": lc.get("hedge_order_link_id"),
            "confirmed_trigger_price": lc.get("hedge_trigger_price"),
        }
    sim_did = str(mapped.get("drawing_id") or "")
    live_ref = live_ref or str(mapped.get("live_line_ref") or "")
    if preview:
        for line in preview.get("action_lines") or []:
            if not isinstance(line, dict):
                continue
            ref = str(line.get("live_line_ref") or "")
            ex_oid = str(line.get("exchange_order_id") or "")
            if live_ref and ref == live_ref:
                sim_did = sim_did or str(line.get("sim_drawing_id") or "")
                break
            if ex_oid and ex_oid == str(mapped.get("order_id") or ""):
                sim_did = sim_did or str(line.get("sim_drawing_id") or "")
                live_ref = ref or live_ref
                break
        if not sim_did:
            for line in preview.get("action_lines") or []:
                if str(line.get("hedge_action") or "") == "hedge_open_50":
                    sim_did = str(line.get("sim_drawing_id") or "")
                    live_ref = live_ref or str(line.get("live_line_ref") or "")
                    break
    return {
        "live_line_ref": live_ref,
        "order_id": str(mapped.get("order_id") or ""),
        "sim_drawing_id": sim_did,
    }


def overlay_conflicts_with_real_hedge_open(
    o: dict[str, Any],
    *,
    hedge_setup_id: str,
    bind: dict[str, Any],
) -> bool:
    if not isinstance(o, dict):
        return False
    setup = str(hedge_setup_id or "").replace("-live", "")
    real_oid = overlay_id(setup, "hedge_open_real")
    oid = str(o.get("id") or "")
    meta = o.get("metadata") or {}
    kind = _exit_kind(meta)
    if kind == "hedge_open_real":
        return bool(oid and oid != real_oid)
    sim_did = str(bind.get("sim_drawing_id") or "")
    order_id = str(bind.get("order_id") or "")
    if sim_did:
        did = str(meta.get("drawing_id") or "")
        if did == sim_did or oid == f"{sim_did}:line" or oid == sim_did:
            return True
    action = str(meta.get("hedge_action") or "")
    if action == "hedge_open_50" and not kind:
        if order_id and str(meta.get("exchange_order_id") or meta.get("hlm_live_real_order_id") or "") == order_id:
            return True
        if sim_did and str(meta.get("drawing_id") or "") == sim_did:
            return True
        if sim_did:
            return False
        return True
    return False


def strip_conflicting_hedge_drawing_overlays(
    overlays: list[dict[str, Any]],
    *,
    hedge_setup_id: str,
    session: dict[str, Any] | None = None,
    preview: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    bind = real_hedge_open_overlay_active(session, preview)
    if not bind:
        return overlays
    return [
        o
        for o in overlays
        if isinstance(o, dict)
        and not overlay_conflicts_with_real_hedge_open(
            o, hedge_setup_id=hedge_setup_id, bind=bind
        )
    ]


def _order_map_row_for_action(
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    hedge_action: str,
) -> tuple[str | None, dict[str, Any] | None]:
    action = str(hedge_action or "").strip()
    if not action or not session:
        return None, None
    for ref, row in (session.get("order_map") or {}).items():
        if ref == LIVE_ENTRY_REF or not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != action:
            continue
        if not str(row.get("order_id") or "").strip():
            continue
        return str(ref), dict(row)
    return None, None


def real_partial_tp_binding(
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not session or not session.get("real_session_active"):
        return None
    ref, mapped = _order_map_row_for_action(session, preview, "hedge_close_25")
    if mapped and not str(mapped.get("order_id") or "").strip():
        mapped = None
    if not mapped:
        lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
        oid = str(lc.get("tp_order_id") or "").strip()
        if not oid or not lc.get("tp_ack"):
            return None
        close_ref = ""
        close_did = ""
        for line in (preview or {}).get("action_lines") or []:
            if str(line.get("hedge_action") or "") == "hedge_close_25":
                close_ref = str(line.get("live_line_ref") or "")
                close_did = str(line.get("sim_drawing_id") or "")
                break
        trig = None
        for line in (preview or {}).get("action_lines") or []:
            if str(line.get("hedge_action") or "") == "hedge_close_25":
                trig = line.get("trigger_price_exchange")
                break
        mapped = {
            "order_id": oid,
            "confirmed_trigger_price": trig,
            "drawing_id": close_did,
            "chart_kind": _HEDGE_CLOSE_PARTIAL_TP_KIND,
        }
        ref = close_ref or None
    sim_did = str(mapped.get("drawing_id") or "")
    if preview and not sim_did:
        for line in preview.get("action_lines") or []:
            if str(line.get("live_line_ref") or "") == str(ref or ""):
                sim_did = str(line.get("sim_drawing_id") or "")
                break
    return {
        "live_line_ref": ref,
        "order_id": str(mapped.get("order_id") or ""),
        "sim_drawing_id": sim_did,
        "chart_kind": _HEDGE_CLOSE_PARTIAL_TP_KIND,
        "representation": "hlm_exit_overlay",
    }


def real_partial_tp_bindings(session, preview):
    if not session or not session.get("real_session_active"):
        return []
    bindings = []
    for ref, mapped in (session.get("order_map") or {}).items():
        if not isinstance(mapped, dict):
            continue
        if (
            mapped.get("hedge_action") != "hedge_close_25"
            and mapped.get("chart_kind") != _HEDGE_CLOSE_PARTIAL_TP_KIND
        ):
            continue
        oid = str(mapped.get("order_id") or "")
        if not oid:
            continue
        did = str(mapped.get("drawing_id") or "")
        if not did:
            for line in (preview or {}).get("action_lines") or []:
                if str(line.get("live_line_ref") or "") == str(ref):
                    did = str(line.get("sim_drawing_id") or "")
                    break
        bindings.append({
            "live_line_ref": str(ref),
            "order_id": oid,
            "sim_drawing_id": did,
        })
    return bindings


def real_rehedge_binding(
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not session or not session.get("real_session_active"):
        return None
    ref, mapped = _order_map_row_for_action(session, preview, "re_hedge_50")
    if not mapped:
        lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
        oid = str(lc.get("rehedge_order_id") or "").strip()
        if not oid:
            return None
        mapped = {
            "order_id": oid,
            "confirmed_trigger_price": lc.get("rehedge_submitted_trigger"),
            "chart_kind": _RE_HEDGE_REAL_KIND,
        }
    sim_did = str(mapped.get("drawing_id") or "")
    if preview and not sim_did:
        for line in preview.get("action_lines") or []:
            if str(line.get("hedge_action") or "") == "re_hedge_50":
                sim_did = str(line.get("sim_drawing_id") or "")
                ref = ref or str(line.get("live_line_ref") or "")
                break
    return {
        "live_line_ref": ref,
        "order_id": str(mapped.get("order_id") or ""),
        "sim_drawing_id": sim_did,
        "chart_kind": _RE_HEDGE_REAL_KIND,
        "representation": "hlm_exit_overlay",
    }


def rehedge_canonical_on_promoted_drawing(workspace: Any, *, symbol: str) -> str | None:
    """When the bound re-hedge hline is HLM_REAL, skip duplicate exit overlay."""
    from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER
    from .hlm_hedge_schema_v1 import is_hedge_hline_metadata

    sym = str(symbol or "").upper()
    if workspace is None:
        return None
    for drawing in workspace.drawings.get_drawings(sym, include_hidden=True):
        if drawing.drawing_type != "hline":
            continue
        meta = dict(drawing.metadata or {})
        if str(meta.get("hedge_action") or "") != "re_hedge_50":
            continue
        if not is_hedge_hline_metadata(meta):
            continue
        if str(meta.get("owner") or "") == HLM_SIM_OWNER:
            continue
        if not str(meta.get("hlm_exchange_order_id") or "").strip():
            continue
        return str(drawing.drawing_id or "")
    return None


def sim_hline_suppressed_for_canonical_real(
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    drawing_id: str,
    meta: dict[str, Any],
) -> bool:
    """Hide SIM/DRAFT hedge hlines when the canonical REAL representation is active."""
    from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER
    from .hlm_live_drawing_ownership_release_v1 import HLM_REAL_OWNER
    from .hlm_hedge_lifecycle_v1 import HEDGE_FILLED, HEDGE_PARTIALLY_FILLED

    did = str(drawing_id or "").strip()
    if not did:
        return False
    action = str(meta.get("hedge_action") or "")
    owner = str(meta.get("owner") or "")
    if action == "hedge_open_50":
        bind = real_hedge_open_overlay_active(session, preview)
        lc = dict((session or {}).get("hedge_lifecycle_p1hfg") or {})
        state = str(lc.get("hedge_state") or "")
        if state in (HEDGE_FILLED, HEDGE_PARTIALLY_FILLED) or meta.get("exchange_status") == "FILLED":
            return True
        if bind and str(bind.get("sim_drawing_id") or "") == did:
            return True
    if action in ("initial_long_tp", "initial_short_tp") and session:
        from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real
        from .hlm_live_terminal_order_chart_v1 import initial_long_tp_drawing_retired

        profile = direction_profile_for_real(session, preview)
        if action == profile.initial_tp_hedge_action and initial_long_tp_drawing_retired(session, profile=profile):
            return True
    if action == "hedge_close_25":
        for tp_bind in real_partial_tp_bindings(session, preview):
            if str(tp_bind.get("sim_drawing_id") or "") == did:
                return True
            tp_oid = str(tp_bind.get("order_id") or "")
            ex_oid = str(meta.get("hlm_exchange_order_id") or meta.get("exchange_order_id") or "")
            if tp_oid and ex_oid == tp_oid:
                return True
    if action == "re_hedge_50":
        rh_bind = real_rehedge_binding(session, preview)
        if not rh_bind:
            return False
        if str(rh_bind.get("sim_drawing_id") or "") == did:
            return True
        rh_oid = str(rh_bind.get("order_id") or "")
        ex_oid = str(meta.get("hlm_exchange_order_id") or meta.get("exchange_order_id") or "")
        if rh_oid and ex_oid == rh_oid:
            return True
    return False


def overlay_conflicts_with_real_partial_tp(
    o: dict[str, Any],
    *,
    hedge_setup_id: str,
    bind: dict[str, Any],
) -> bool:
    if not isinstance(o, dict):
        return False
    setup = str(hedge_setup_id or "").replace("-live", "")
    real_oid = overlay_id(setup, _HEDGE_CLOSE_PARTIAL_TP_KIND)
    oid = str(o.get("id") or "")
    meta = o.get("metadata") or {}
    kind = _exit_kind(meta)
    if kind == _HEDGE_CLOSE_PARTIAL_TP_KIND:
        return False
    sim_did = str(bind.get("sim_drawing_id") or "")
    if sim_did:
        did = str(meta.get("drawing_id") or "")
        if did == sim_did or oid == f"{sim_did}:line" or oid == sim_did:
            return True
    if str(meta.get("hedge_action") or "") == "hedge_close_25" and not kind:
        bound_oid = str(bind.get("order_id") or "")
        ex_oid = str(
            meta.get("exchange_order_id")
            or meta.get("hlm_exchange_order_id")
            or ""
        )
        return bool(bound_oid and ex_oid == bound_oid)
    return False


def overlay_conflicts_with_real_rehedge(
    o: dict[str, Any],
    *,
    hedge_setup_id: str,
    bind: dict[str, Any],
) -> bool:
    if not isinstance(o, dict):
        return False
    setup = str(hedge_setup_id or "").replace("-live", "")
    real_oid = overlay_id(setup, _RE_HEDGE_REAL_KIND)
    oid = str(o.get("id") or "")
    meta = o.get("metadata") or {}
    kind = _exit_kind(meta)
    if kind == _RE_HEDGE_REAL_KIND:
        return bool(oid and oid != real_oid)
    sim_did = str(bind.get("sim_drawing_id") or "")
    if sim_did:
        did = str(meta.get("drawing_id") or "")
        if did == sim_did or oid == f"{sim_did}:line" or oid == sim_did:
            return True
    if str(meta.get("hedge_action") or "") == "re_hedge_50" and not kind:
        rh_oid = str(bind.get("order_id") or "")
        ex_oid = str(meta.get("hlm_exchange_order_id") or meta.get("exchange_order_id") or "")
        if rh_oid and ex_oid == rh_oid:
            return True
        if sim_did:
            return True
    return False


def strip_conflicting_rehedge_drawing_overlays(
    overlays: list[dict[str, Any]],
    *,
    hedge_setup_id: str,
    session: dict[str, Any] | None = None,
    preview: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    bind = real_rehedge_binding(session, preview)
    if not bind:
        return overlays
    return [
        o
        for o in overlays
        if isinstance(o, dict)
        and not overlay_conflicts_with_real_rehedge(o, hedge_setup_id=hedge_setup_id, bind=bind)
    ]


def strip_conflicting_partial_tp_drawing_overlays(
    overlays: list[dict[str, Any]],
    *,
    hedge_setup_id: str,
    session: dict[str, Any] | None = None,
    preview: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    bindings = real_partial_tp_bindings(session, preview)
    if not bindings:
        return overlays
    return [
        o
        for o in overlays
        if isinstance(o, dict)
        and not any(
            overlay_conflicts_with_real_partial_tp(
                o, hedge_setup_id=hedge_setup_id, bind=bind
            )
            for bind in bindings
        )
    ]


def _is_canonical_real_exit_overlay(o: dict[str, Any]) -> bool:
    """REAL hlm-exit overlays share bound drawing_id with SIM hlines — never suppress them here."""
    if not isinstance(o, dict):
        return False
    meta = o.get("metadata") or {}
    kind = _exit_kind(meta)
    if kind in (_HEDGE_CLOSE_PARTIAL_TP_KIND, _RE_HEDGE_REAL_KIND, "hedge_open_real"):
        return True
    oid = str(o.get("id") or "")
    return oid.startswith("hlm-exit:") and bool(meta.get("hlm_system"))


def filter_canonical_suppressed_drawing_overlays(
    overlays: list[dict[str, Any]],
    *,
    symbol: str,
    session: dict[str, Any] | None,
    preview: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    sym = str(symbol or "").upper()
    if not session or not session.get("real_session_active"):
        return overlays
    out: list[dict[str, Any]] = []
    for o in overlays:
        if not isinstance(o, dict):
            out.append(o)
            continue
        from .hlm_live_terminal_order_chart_v1 import (
            overlay_is_confirmed_position_reference,
            real_execution_overlay_terminal,
        )

        if overlay_is_confirmed_position_reference(o):
            out.append(o)
            continue
        if _is_canonical_real_exit_overlay(o):
            meta_cr = dict(o.get("metadata") or {})
            if (
                str(meta_cr.get("hedge_action") or "") == "hedge_close_25"
                and not (
                    str(o.get("id") or "").startswith("hlm-exit:")
                    and _exit_kind(meta_cr) == _HEDGE_CLOSE_PARTIAL_TP_KIND
                    and str(meta_cr.get("live_line_ref") or "")
                    and str(meta_cr.get("order_id") or meta_cr.get("exchange_order_id") or "")
                )
            ):
                from .hlm_live_terminal_order_chart_v1 import partial_tp_drawing_retired

                if partial_tp_drawing_retired(session, meta=meta_cr, preview=preview):
                    continue
            if real_execution_overlay_terminal(o, session):
                continue
            out.append(o)
            continue
        meta = dict(o.get("metadata") or {})
        did = str(meta.get("drawing_id") or "")
        oid = str(o.get("id") or "")
        if not did and oid.endswith(":line"):
            did = oid[: -len(":line")]
        action = str(meta.get("hedge_action") or "")
        if action == "hedge_close_25":
            from .hlm_live_terminal_order_chart_v1 import partial_tp_drawing_retired

            if partial_tp_drawing_retired(session, meta=meta, preview=preview):
                try:
                    from .hlm_execution_trace_v1 import trace_chart_line_canonical

                    trace_chart_line_canonical(
                        decision="suppress_filled_partial_tp_drawing",
                        drawing_id=did or None,
                        hedge_action=action,
                        representation="terminal_partial_tp_retired",
                    )
                except Exception:
                    pass
                continue
        if did and meta.get("hedge_action") and sim_hline_suppressed_for_canonical_real(
            session, preview, did, meta
        ):
            try:
                from .hlm_execution_trace_v1 import trace_chart_line_canonical

                trace_chart_line_canonical(
                    decision="suppress_sim_drawing_overlay",
                    drawing_id=did,
                    hedge_action=str(meta.get("hedge_action") or ""),
                    representation="hidden_for_real_exit",
                )
            except Exception:
                pass
            continue
        out.append(o)
    return out