"""Extra simulation chart lines: actual avg entries, projected BE preview, manual lab entry."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_overlays_v1 import overlay_id


def strip_hlm_system_overlays(overlays: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove prior HLM chart overlays so lifecycle is replace-not-merge."""
    out: list[dict[str, Any]] = []
    for o in overlays:
        if not isinstance(o, dict):
            continue
        oid = str(o.get("id") or "")
        meta = o.get("metadata") or {}
        if oid.startswith("hlm-exit:") or meta.get("hlm_system"):
            continue
        out.append(o)
    return out


def build_manual_lab_chart_overlays(status: dict[str, Any]) -> list[dict[str, Any]]:
    """Single overlay set derived from the same hlm_status payload as the panel."""
    mode = str(status.get("mode") or "")
    if mode == "MANUAL_LAB_PREPARED":
        return append_manual_lab_prepared_overlays([], status=status)
    from .hlm_exit_service_v1 import build_exit_overlays_for_symbol, sync_exit_levels

    sym = str(status.get("symbol") or "").upper()
    st = sync_exit_levels(dict(status))
    rows = build_exit_overlays_for_symbol(sym, st)
    return append_simulation_overlays(rows, status=st)


def append_manual_lab_prepared_overlays(
    overlays: list[dict[str, Any]],
    *,
    status: dict[str, Any],
) -> list[dict[str, Any]]:
    """LONG LIMIT (prepared) + PROJECTED BE before first fill."""
    if str(status.get("mode") or "") != "MANUAL_LAB_PREPARED":
        return overlays
    lab = status.get("manual_sim_lab") or {}
    pe = lab.get("pending_entry")
    if not pe or str(pe.get("status") or "") != "PREPARED_SIM":
        return overlays
    sym = str(status.get("symbol") or "").upper()
    setup = str(status.get("hedge_setup_id") or lab.get("sim_setup_id") or "")
    if not sym or not setup:
        return overlays
    from .hlm_entry_overlay_exclusivity_v1 import entry_coordination_active
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import live_setup_id_from_hedge

    if (status.get("real_pending_entry") or {}).get("active"):
        return overlays
    if status.get("pending_entry_session_active") or status.get("real_entry_coordination_active"):
        return overlays
    try:
        sid = live_setup_id_from_hedge(setup)
        sess = load_real_session(sym, sid)
        if entry_coordination_active(sess, status=status):
            return overlays
    except Exception:
        pass
    out = list(overlays)
    try:
        lpx = float(pe.get("limit_price") or pe.get("assumed_fill_price") or 0)
    except (TypeError, ValueError):
        return overlays
    if lpx <= 0:
        return overlays
    qty = str(pe.get("qty") or "")
    lpx_disp = pe.get("limit_price") or pe.get("assumed_fill_price")
    label = f"LONG LIMIT (PREPARED) · {qty} @ {lpx_disp}"
    out.append(
        {
            "id": overlay_id(setup, "long_limit_prepared"),
            "type": "line",
            "kind": "horizontal",
            "symbol": sym,
            "price": lpx,
            "label_text": label,
            "axis_price_label": str(lpx_disp),
            "style": {"color": "#1b5e20", "width": 2, "line_style": "dashed", "opacity": 0.95},
            "metadata": {
                "hlm_system": True,
                "hlm_exit_kind": "long_limit_prepared",
                "hlm_pending_entry": True,
                "hedge_action": "main_long_open",
                "hedge_setup_id": setup,
                "locked": False,
                "draggable": True,
                "simulation_only": True,
                "prepared_entry": True,
                "hit_test": True,
                "drag_handler": "long_limit_prepared",
                "execution_status": "PREPARED_SIM",
                "not_live_filled": True,
            },
            "visible": True,
        }
    )
    be = status.get("combined_be") or {}
    if be.get("price") and str(be.get("calculation_status") or "") == "projected":
        try:
            be_px = float(be["price"])
        except (TypeError, ValueError):
            be_px = None
        if be_px and be_px > 0:
            out.append(
                {
                    "id": overlay_id(setup, "projected_combined_be"),
                    "type": "line",
                    "kind": "horizontal",
                    "symbol": sym,
                    "price": be_px,
                    "label_text": "PROJECTED COMBINED BE (SIM)",
                    "axis_price_label": str(be["price"]),
                    "style": {"color": "#90caf9", "width": 2, "line_style": "dashed", "opacity": 0.95},
                    "metadata": {
                        "hlm_system": True,
                        "hlm_exit_kind": "projected_combined_be",
                        "hedge_setup_id": setup,
                        "locked": True,
                        "draggable": False,
                        "simulation_only": True,
                    },
                    "visible": True,
                }
            )
    return out


def append_simulation_overlays(
    overlays: list[dict[str, Any]],
    *,
    status: dict[str, Any],
) -> list[dict[str, Any]]:
    if str(status.get("mode") or "") == "MANUAL_LAB_PREPARED":
        return overlays
    if not status.get("simulation") and status.get("data_source") != "SIMULATION":
        return overlays
    sym = str(status.get("symbol") or "").upper()
    setup = str(status.get("hedge_setup_id") or "")
    if not sym or not setup:
        return overlays
    acct = status.get("accounting") or {}
    be = (status.get("combined_be") or {}).get("price")
    out = list(overlays)

    def _hline(kind: str, price: str, *, color: str, label: str, line_style: str = "solid") -> None:
        out.append(
            {
                "id": overlay_id(setup, kind),
                "type": "line",
                "kind": "horizontal",
                "symbol": sym,
                "price": float(price),
                "label_text": label,
                "axis_price_label": price,
                "style": {"color": color, "width": 2, "line_style": line_style, "opacity": 1.0},
                "metadata": {
                    "hlm_system": True,
                    "hlm_exit_kind": kind,
                    "hedge_setup_id": setup,
                    "locked": True,
                    "draggable": False,
                    "simulation_only": True,
                },
                "visible": True,
            }
        )

    l_avg = acct.get("long_avg")
    s_avg = acct.get("short_avg")
    l_qty = Decimal(str(acct.get("long_qty") or "0"))
    s_qty = Decimal(str(acct.get("short_qty") or "0"))
    if l_avg and l_qty > 0:
        _hline("actual_long_avg", str(l_avg), color="#66bb6a", label="ACTUAL LONG AVG (SIM)")
    if s_avg and s_qty > 0:
        _hline("actual_short_avg", str(s_avg), color="#f06292", label="ACTUAL SHORT AVG (SIM)")
    if be and s_qty == 0 and l_avg and l_qty > 0:
        try:
            from .hlm_combined_be_v1 import compute_combined_be
            from .hlm_manual_sim_lab_v1 import load_bundle, _snapshot_from_accounting

            bundle = load_bundle(symbol=sym, hedge_setup_id=setup)
            if bundle and bundle.fills:
                acct_obj = bundle.accounting
                snap = _snapshot_from_accounting(bundle, acct_obj)
                be_obj = compute_combined_be(acct_obj, snap, calculated_at="")
                if be_obj.price is not None:
                    _hline(
                        "effective_long_be",
                        format(be_obj.price, "f"),
                        color="#90caf9",
                        label="EFFECTIVE LONG BE (SIM)",
                        line_style="dotted",
                    )
        except Exception:
            pass
    return out