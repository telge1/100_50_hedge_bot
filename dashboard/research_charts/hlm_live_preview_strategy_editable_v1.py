"""REAL pre-submit preview drag eligibility (Partial TP + Re-Hedge planned targets only)."""

from __future__ import annotations

from typing import Any

from .hlm_hedge_lifecycle_v1 import (
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    REHEDGE_QTY_AMEND_SUBMITTING,
    REHEDGE_QTY_AMEND_UNKNOWN,
    REHEDGE_SUBMITTING,
    REHEDGE_UNKNOWN,
    TP_ACTIVE,
    TP_FILLED,
    TP_PARTIALLY_FILLED,
    TP_SUBMITTING,
    TP_UNKNOWN,
)


_REHEDGE_BLOCK_STATES = frozenset(
    {
        REHEDGE_SUBMITTING,
        REHEDGE_ACTIVE,
        REHEDGE_FILLED,
        REHEDGE_UNKNOWN,
        REHEDGE_QTY_AMEND_SUBMITTING,
        REHEDGE_QTY_AMEND_UNKNOWN,
    }
)

_TP_BLOCK_STATES = frozenset(
    {
        TP_SUBMITTING,
        TP_ACTIVE,
        TP_PARTIALLY_FILLED,
        TP_FILLED,
        TP_UNKNOWN,
    }
)


def _lifecycle(session_doc: dict[str, Any] | None) -> dict[str, Any]:
    doc = session_doc or {}
    lc = doc.get("hedge_lifecycle_p1hfg")
    return dict(lc) if isinstance(lc, dict) else {}


def _order_map_rows(session_doc: dict[str, Any] | None, hedge_action: str) -> list[dict[str, Any]]:
    doc = session_doc or {}
    om = doc.get("order_map") if isinstance(doc.get("order_map"), dict) else {}
    out: list[dict[str, Any]] = []
    for row in om.values():
        if not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != hedge_action:
            continue
        out.append(row)
    return out


def _bound_order_id(session_doc: dict[str, Any] | None, hedge_action: str) -> str | None:
    for row in _order_map_rows(session_doc, hedge_action):
        oid = str(row.get("order_id") or "").strip()
        if oid:
            return oid
    return None


def _flat_reconciled_strategy_template_editable(session_doc: dict[str, Any] | None) -> bool:
    from .hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
    from .hlm_live_pending_entry_v1 import pending_entry_session_active

    doc = session_doc or {}
    if doc.get("real_session_active"):
        return False
    if doc.get("entry_submit_inflight") or doc.get("entry_amend_inflight"):
        return False
    if pending_entry_session_active(doc):
        return False
    return str(doc.get("entry_submit_status") or "") == FLAT_RECONCILE_STATUS


def rehedge_preview_strategy_editable(
    session_doc: dict[str, Any] | None,
    preview: dict[str, Any] | None = None,
) -> bool:
    """Planned re-hedge target may change via preview/drag (zero exchange writes)."""
    _ = preview
    if _flat_reconciled_strategy_template_editable(session_doc):
        return True
    if not (session_doc or {}).get("real_session_active"):
        return False
    lc = _lifecycle(session_doc)
    rh_state = str(lc.get("rehedge_state") or "")
    if rh_state in _REHEDGE_BLOCK_STATES:
        return False
    if _bound_order_id(session_doc, "re_hedge_50"):
        return False
    if str(lc.get("rehedge_order_id") or "").strip():
        return False
    if lc.get("rehedge_ack") or lc.get("rehedge_submitted_qty"):
        return False
    if session_doc.get("rehedge_submit_inflight"):
        return False
    intent = session_doc.get("coordinator_intent") if isinstance(session_doc.get("coordinator_intent"), dict) else {}
    if str(intent.get("rehedge") or "").lower() in ("submitting", "submitted", "active"):
        return False
    return True


def initial_long_tp_exchange_amend_editable(
    session_doc: dict[str, Any] | None,
    preview: dict[str, Any] | None = None,
    *,
    initial_tp_chart: dict[str, Any] | None = None,
) -> bool:
    """Initial LONG TP trading-stop amend via chart drag (REAL initial phase only)."""
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    profile = direction_profile_for_real(session_doc or {}, preview)
    if _flat_reconciled_strategy_template_editable(session_doc):
        clu = (preview or {}).get("chart_line_unified") or {}
        return (
            str(clu.get("hedge_action") or "") == profile.initial_tp_hedge_action
            and bool(str(clu.get("drawing_id") or ""))
        )
    doc = session_doc or {}
    if not doc.get("real_session_active"):
        return False
    if doc.get("dynamic_exits_armed") or doc.get("setup_completed"):
        return False
    from .hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed

    leg = (doc.get("exit_legs") or {}).get(profile.initial_tp_exit_leg_key) or {}
    if not leg_is_exchange_confirmed(leg):
        return False
    if initial_tp_chart is None:
        from .hlm_live_real_exit_status_v1 import project_initial_long_tp_chart_for_real_state

        initial_tp_chart = project_initial_long_tp_chart_for_real_state(
            doc,
            symbol=str(doc.get("symbol") or (preview or {}).get("symbol") or ""),
            live_setup_id=str(doc.get("live_setup_id") or (preview or {}).get("live_setup_id") or ""),
            preview=preview,
        )
    return (
        initial_tp_chart.get("blue_line_exchange_draggable") is True
        and str(initial_tp_chart.get("initial_tp_hedge_action") or "")
        == profile.initial_tp_hedge_action
        and bool(str(initial_tp_chart.get("authoritative_sim_drawing_id") or ""))
    )


def partial_tp_preview_strategy_editable(
    session_doc: dict[str, Any] | None,
    preview: dict[str, Any] | None = None,
) -> bool:
    """Planned partial TP target may change via preview/drag before exchange TP order."""
    _ = preview
    if _flat_reconciled_strategy_template_editable(session_doc):
        return True
    if not (session_doc or {}).get("real_session_active"):
        return False
    lc = _lifecycle(session_doc)
    tp_state = str(lc.get("tp_state") or "")
    if tp_state in _TP_BLOCK_STATES:
        return False
    if _bound_order_id(session_doc, "hedge_close_25"):
        return False
    if lc.get("tp_ack") or lc.get("tp_submitted_qty"):
        return False
    if lc.get("first_tp_done"):
        return False
    intent = session_doc.get("coordinator_intent") if isinstance(session_doc.get("coordinator_intent"), dict) else {}
    if str(intent.get("partial_tp") or intent.get("tp") or "").lower() in (
        "submitting",
        "submitted",
        "active",
    ):
        return False
    return True


def build_preview_strategy_editable_payload(
    session_doc: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    *,
    symbol: str,
    live_setup_id: str,
    initial_tp_chart: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

    doc = session_doc or {}
    profile = direction_profile_for_real(doc, preview)
    return {
        "symbol": str(symbol or "").strip().upper(),
        "live_setup_id": str(live_setup_id or "").strip(),
        "trade_generation": doc.get("trade_generation"),
        "re_hedge_50": rehedge_preview_strategy_editable(doc, preview),
        "hedge_close_25": partial_tp_preview_strategy_editable(doc, preview),
        profile.initial_tp_hedge_action: initial_long_tp_exchange_amend_editable(
            doc, preview, initial_tp_chart=initial_tp_chart
        ),
    }


def assert_preview_strategy_editable_for_drag(
    session_doc: dict[str, Any] | None,
    preview: dict[str, Any] | None,
    *,
    hedge_action: str,
) -> None:
    from .hlm_hedge_schema_v1 import HlmHedgeValidationError

    action = str(hedge_action or "")
    if action == "re_hedge_50":
        if not rehedge_preview_strategy_editable(session_doc, preview):
            raise HlmHedgeValidationError("rehedge_preview_locked")
        return
    if action == "hedge_close_25":
        if not partial_tp_preview_strategy_editable(session_doc, preview):
            raise HlmHedgeValidationError("partial_tp_preview_locked")
        return
    if action in ("initial_long_tp", "initial_short_tp"):
        from .hlm_live_real_exit_lifecycle_v1 import direction_profile_for_real

        profile = direction_profile_for_real(session_doc or {}, preview)
        if (
            action != profile.initial_tp_hedge_action
            or not initial_long_tp_exchange_amend_editable(session_doc, preview)
        ):
            raise HlmHedgeValidationError(f"{action}_exchange_amend_locked")
        return