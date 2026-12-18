"""Preview action-line read model: merge exchange metadata without session writes."""

from __future__ import annotations

from typing import Any

from .runtime_ports import trace_chart_line_canonical

SYNC_STALE = "STALE"
SYNC_SYNCED = "SYNCED"

PREVIEW_ACTION_LINE_EXCLUDED_ACTIONS = frozenset({"initial_long_tp"})

EXECUTION_STATUS_ACTIVE = "ACTIVE"
EXECUTION_STATUS_FILLED = "FILLED"

_HEDGE_FILLED = "HEDGE_FILLED"
_HEDGE_PARTIALLY_FILLED = "HEDGE_PARTIALLY_FILLED"


def chart_hline_in_preview_action_lines(hedge_action: str) -> bool:
    return str(hedge_action or "") not in PREVIEW_ACTION_LINE_EXCLUDED_ACTIONS


def merge_confirmed_exchange_metadata_on_action_lines(
    lines: list[dict[str, Any]],
    *,
    preview: dict[str, Any] | None,
    symbol: str,
    session_doc: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Preserve REAL order_map bindings when chart-driven preview lines are rebuilt (read-only session)."""
    sess = session_doc
    omap = dict((sess or {}).get("order_map") or {})
    lc = dict((sess or {}).get("hedge_lifecycle_p1hfg") or {})
    existing = {str(r.get("sim_drawing_id") or ""): r for r in (preview or {}).get("action_lines") or [] if isinstance(r, dict)}
    out: list[dict[str, Any]] = []
    merged_count = 0
    for line in lines:
        row = dict(line)
        ref = str(row.get("live_line_ref") or "")
        did = str(row.get("sim_drawing_id") or "")
        action = str(row.get("hedge_action") or "")
        mapped = dict(omap.get(ref) or {}) if ref else {}
        if not mapped.get("order_id") and did:
            for _r, m in omap.items():
                if str((m or {}).get("drawing_id") or "") == did and str((m or {}).get("order_id") or ""):
                    mapped = dict(m)
                    ref = ref or str(_r)
                    row["live_line_ref"] = ref
                    break
        oid = str(mapped.get("order_id") or "").strip()
        if oid:
            if str(mapped.get("exchange_status") or "") == "Filled":
                row["exchange_status"] = EXECUTION_STATUS_FILLED
                row["armed"] = False
            else:
                row["exchange_status"] = EXECUTION_STATUS_ACTIVE
            row["exchange_order_id"] = oid
            trig = mapped.get("confirmed_trigger_price")
            if trig not in (None, ""):
                row["exchange_trigger_price"] = str(trig)
                row["trigger_price_exchange"] = str(trig)
                row["trigger_price_raw"] = str(trig)
            merged_count += 1
        elif (
            sess
            and sess.get("real_session_active")
            and action == "hedge_open_50"
            and (
                str(lc.get("hedge_state") or "") in (_HEDGE_FILLED, _HEDGE_PARTIALLY_FILLED)
                or row.get("hedge_fill_demoted")
            )
        ):
            row["exchange_status"] = EXECUTION_STATUS_FILLED
            row["armed"] = False
            row["hedge_fill_demoted"] = True
        else:
            prior = existing.get(did) if did else None
            if prior and str(prior.get("exchange_order_id") or "") and sess and sess.get("real_session_active"):
                for key in (
                    "exchange_status",
                    "exchange_order_id",
                    "exchange_trigger_price",
                    "trigger_price_exchange",
                    "trigger_price_raw",
                    "hedge_fill_demoted",
                    "armed",
                ):
                    if prior.get(key) is not None:
                        row[key] = prior[key]
                merged_count += 1
        out.append(row)
    if merged_count:
        trace_chart_line_canonical(
            decision="preview_action_lines_merge_order_map",
            representation="session_order_map",
            binding_ok=True,
            binding_detail={"merged_lines": merged_count},
            symbol=str(symbol or "").upper(),
            live_setup_id=str((preview or {}).get("live_setup_id") or (sess or {}).get("live_setup_id") or "") or None,
        )
    return out