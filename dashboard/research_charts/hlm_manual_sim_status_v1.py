"""HLM manual lab status shaping — isolate from dev scenarios A–G."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_manual_sim_lab_v1 import SimLabBundle, manual_lab_engaged


def manual_lab_ssot(bundle: SimLabBundle | None) -> bool:
    """When true, panel/accounting/overlays must not use dev scenarios A–G."""
    return bundle is not None and manual_lab_engaged(bundle)


def blocks_dev_scenario(bundle: SimLabBundle | None) -> bool:
    """Block scenario fallback while manual lab has pending entry and/or sim fills."""
    return manual_lab_ssot(bundle)


def empty_pre_fill_status(base: dict[str, Any], bundle: SimLabBundle) -> dict[str, Any]:
    """Panel state before first simulated fill: no legacy scenario positions."""
    sym = bundle.symbol.upper()
    out = dict(base)
    out["simulation"] = True
    out["simulation_lab"] = True
    out["data_source"] = "SIMULATION"
    out["mode"] = "MANUAL_LAB_PREPARED"
    out["bias"] = "LONG"
    out["snapshot_status"] = "inactive"
    out["position_snapshot"] = None
    out["position"] = {
        "long_size": "0",
        "long_entry_avg": None,
        "short_size": "0",
        "short_entry_avg": None,
        "current_hedge_pct": 0,
        "original_main_qty": None,
        "mark_price": bundle.pending_entry.get("assumed_fill_price") if bundle.pending_entry else None,
    }
    out["pnl"] = {
        "long_pnl": "0",
        "short_pnl": "0",
        "realized_hedge_pnl": "0",
        "fees_paid": "0",
        "fees_funding": "0",
        "total_net_pnl": "0",
        "break_even": None,
        "expected_exit": {},
    }
    out["accounting"] = {
        "hedge_setup_id": bundle.sim_setup_id,
        "symbol": sym,
        "original_main_position_qty": None,
        "long_qty": "0",
        "short_qty": "0",
        "realized_gross_pnl": "0",
        "fees_paid": "0",
        "funding_net": "0",
        "fill_count": 0,
        "accounting_status": "ok",
        "data_source": "SIMULATION",
    }
    out["combined_be"] = {
        "price": None,
        "calculation_status": "pending_first_fill",
        "calculation_revision": None,
    }
    out["exit_levels"] = {
        "exit_status": "unavailable",
        "long_tp_price": None,
        "short_sl_price": None,
        "long_tp_distance_pct": None,
        "short_sl_distance_pct": None,
    }
    out["calculation_status"] = "pending_first_fill"
    return out


def idle_manual_sim_draft(base: dict[str, Any], *, symbol: str, hedge_setup_id: str | None) -> dict[str, Any]:
    """No manual lab data — DRAFT panel, no dev scenario positions or exit overlays."""
    out = dict(base)
    out["mode"] = "DRAFT"
    out["simulation"] = False
    out["simulation_lab"] = False
    out["data_source"] = None
    out["bias"] = None
    out["snapshot_status"] = "inactive"
    out["position_snapshot"] = None
    out["calculation_status"] = None
    out["position"] = {
        "long_size": "0",
        "long_entry_avg": None,
        "short_size": "0",
        "short_entry_avg": None,
        "max_hedge_pct": 50,
        "current_hedge_pct": 0,
        "net_exposure": None,
        "mark_price": None,
        "original_main_qty": None,
    }
    out["accounting"] = None
    out["pnl"] = {
        "long_pnl": "0",
        "short_pnl": "0",
        "realized_hedge_pnl": "0",
        "fees_funding": "0",
        "total_net_pnl": "0",
        "break_even": None,
        "expected_exit": {},
    }
    out["combined_be"] = {
        "price": None,
        "calculation_status": "unavailable",
        "calculation_revision": None,
    }
    out["exit_levels"] = {
        "exit_status": "unavailable",
        "long_tp_price": None,
        "short_sl_price": None,
        "long_tp_distance_pct": None,
        "short_sl_distance_pct": None,
    }
    out["manual_sim_lab"] = {"simulation_lab_active": False}
    if hedge_setup_id:
        out["hedge_setup_id"] = hedge_setup_id
    out["symbol"] = symbol.upper()
    return out


def should_use_empty_pre_fill(bundle: SimLabBundle | None) -> bool:
    return manual_lab_engaged(bundle) and bundle is not None and not bundle.fills and bundle.pending_entry is not None


def status_from_manual_lab_fills(
    base: dict[str, Any],
    bundle: SimLabBundle,
    lines: list[dict[str, Any]],
) -> dict[str, Any]:
    """Post-fill manual lab: ledger + combined BE + exits (no scenario A–G)."""
    from .hlm_exit_service_v1 import sync_exit_levels
    from .hlm_instrument_precision_v1 import instrument_for_status
    from .hlm_manual_sim_lab_v1 import _snapshot_from_accounting
    from .hlm_position_simulation_v1 import apply_snapshot_to_hlm_status
    from .hlm_simulation_accounting_v1 import enrich_status_with_combined_be

    sym = bundle.symbol.upper()
    acct = bundle.accounting
    snap = _snapshot_from_accounting(bundle, acct)
    merged = apply_snapshot_to_hlm_status(base, snap)
    merged = enrich_status_with_combined_be(merged, snap)
    merged["mode"] = "MANUAL_LAB"
    merged["simulation"] = True
    merged["simulation_lab"] = True
    merged["data_source"] = "SIMULATION"
    merged["lines"] = lines
    merged["hedge_setup_id"] = bundle.hedge_setup_id or merged.get("hedge_setup_id")
    merged = sync_exit_levels(merged)
    merged["instrument"] = instrument_for_status(sym)
    return merged


def find_initial_hedge_line_price(lines: list[dict[str, Any]]) -> Decimal | None:
    for row in lines:
        if str(row.get("hedge_action") or "") == "hedge_open_50" and row.get("price") is not None:
            try:
                return Decimal(str(row["price"]))
            except Exception:
                continue
    return None