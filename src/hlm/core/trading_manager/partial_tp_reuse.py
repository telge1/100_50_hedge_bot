"""Manual reuse of hedge_close_25 after a prior partial TP fill."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from hlm.core.state_machine.lifecycle_merge import TP_ACTIVE, TP_FILLED, TP_SUBMITTING, merge_lifecycle
from hlm.core.state_machine.snapshot_derive import partial_tp_fill_confirmed

HEDGE_CLOSE_25_ACTION = "hedge_close_25"
_PARTIAL_TP_IN_FLIGHT = frozenset({TP_ACTIVE, TP_SUBMITTING, "TP_SUBMITTED"})


def partial_tp_in_flight(lifecycle: dict[str, Any] | None) -> bool:
    return str((lifecycle or {}).get("tp_state") or "") in _PARTIAL_TP_IN_FLIGHT


def partial_tp_manual_reuse_eligible(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any] | None = None,
    short_qty: Decimal | None = None,
) -> bool:
    lc = lifecycle if lifecycle is not None else merge_lifecycle(session_doc)
    if not lc.get("first_tp_done"):
        return False
    if not partial_tp_fill_confirmed(session_doc=session_doc, lifecycle=lc):
        return False
    if partial_tp_in_flight(lc):
        return False
    if short_qty is not None and short_qty <= 0:
        return False
    return True


def archive_filled_partial_tp_for_reuse(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
    filled_order_id: str | None = None,
) -> dict[str, Any]:
    """Archive only the confirmed filled partial TP, never its active sibling."""
    hist = list(session_doc.get("partial_tp_fill_history") or [])
    hist_order_ids = {
        str(h.get("order_id") or "").strip()
        for h in hist
        if h.get("order_id")
    }
    omap = dict(session_doc.get("order_map") or {})
    primary_oid = str(lifecycle.get("tp_order_id") or "").strip()

    owned = {}
    for ref, row in omap.items():
        if not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != HEDGE_CLOSE_25_ACTION:
            continue
        oid = str(row.get("order_id") or "").strip()
        if oid:
            owned[ref] = oid

    oid = str(filled_order_id or "").strip()

    if not oid:
        known_ids = set(owned.values())
        if primary_oid:
            known_ids.add(primary_oid)

        if len(known_ids) != 1:
            return {
                "archived": 0,
                "order_ids": [],
                "reason": "partial_tp_fill_identity_unresolved",
            }

        oid = next(iter(known_ids))

    if oid in hist_order_ids:
        return {"archived": 0, "order_ids": []}

    matching_refs = [
        ref for ref, mapped_oid in owned.items()
        if mapped_oid == oid
    ]

    if not matching_refs and oid != primary_oid:
        return {
            "archived": 0,
            "order_ids": [],
            "reason": "partial_tp_fill_not_owned",
        }

    archived = []

    for ref in matching_refs:
        row = dict(omap[ref])

        archived.append({
            "order_id": oid,
            "live_line_ref": ref,
            "partial_tp_qty": row.get("partial_tp_qty"),
            "confirmed_trigger_price": row.get(
                "confirmed_trigger_price"
            ),
            "archived_at": time.time(),
        })

        row["prior_order_id"] = oid
        row.pop("order_id", None)
        row.pop("order_link_id", None)
        row["exchange_status"] = "FILLED"

        omap[ref] = row

    if archived:
        hist.append(archived[0])
        session_doc["partial_tp_fill_history"] = hist[-30:]
        session_doc["order_map"] = omap

    if oid == primary_oid or (
        not primary_oid
        and len(set(owned.values())) == 1
    ):
        lifecycle["last_filled_tp_order_id"] = oid
        lifecycle.pop("tp_order_id", None)
        lifecycle.pop("tp_order_link_id", None)
        lifecycle["tp_state"] = TP_FILLED
        lifecycle["tp_ack"] = False

    return {
        "archived": len(archived),
        "order_ids": [oid] if archived else [],
    }


def secondary_partial_tp_assignment_eligible(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    live_line_ref: str,
    hedge_qty: Decimal,
) -> bool:
    """An explicitly assigned additional TP within the current hedge cycle."""
    ref = str(live_line_ref or "").strip()

    if not ref or hedge_qty <= 0:
        return False

    lifecycle = merge_lifecycle(session_doc)

    if not lifecycle.get("first_tp_done"):
        return False

    lines = [
        row
        for row in (preview or {}).get("action_lines") or []
        if isinstance(row, dict)
        and row.get("hedge_action") == HEDGE_CLOSE_25_ACTION
        and row.get("live_line_ref")
        and not row.get("hedge_fill_demoted")
        and not row.get("hedge_cancel_demoted")
    ]

    if len(lines) > 2:
        return False

    matching = [
        row for row in lines
        if str(row.get("live_line_ref")) == ref
    ]

    if len(matching) != 1:
        return False

    omap = session_doc.get("order_map") or {}
    mapped = omap.get(ref) or {}

    # A previously submitted or retired line is not a new assignment.
    if (
        mapped.get("order_id")
        or mapped.get("prior_order_id")
        or mapped.get("exchange_status")
    ):
        return False

    tg = session_doc.get("trade_generation")
    sid = str(session_doc.get("live_setup_id") or "")

    if tg is None or not sid:
        return False

    current_rows = [
        row
        for row in omap.values()
        if isinstance(row, dict)
        and row.get("hedge_action") == HEDGE_CLOSE_25_ACTION
        and str(row.get("trade_generation")) == str(tg)
        and str(row.get("live_setup_id") or "") == sid
    ]

    primary_rows = [
        row for row in current_rows
        if row.get("partial_tp_primary") is True
        and (
            row.get("order_id")
            or row.get("prior_order_id")
        )
    ]

    if not primary_rows:
        return False

    active_rows = [
        row for row in current_rows
        if row.get("order_id")
    ]

    if len(active_rows) >= 2:
        return False

    primary_confirmed = any(
        (
            row.get("order_id")
            and str(row.get("order_id")) == str(
                lifecycle.get("tp_order_id") or ""
            )
            and lifecycle.get("tp_ack")
        )
        or (
            row.get("prior_order_id")
            and str(row.get("exchange_status") or "").upper()
            == "FILLED"
        )
        for row in primary_rows
    )

    return bool(primary_confirmed)
