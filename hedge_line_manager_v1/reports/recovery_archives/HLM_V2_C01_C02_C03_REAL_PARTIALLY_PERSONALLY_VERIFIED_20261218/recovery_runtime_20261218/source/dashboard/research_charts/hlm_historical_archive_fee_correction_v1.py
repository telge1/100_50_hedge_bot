"""Auditable historical trade-archive fee corrections without rewriting archived fills."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

_CORRECTION_KEY = "historical_fee_correction_v1"


def _dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    return d if d.is_finite() else None


def _utc_stamp() -> str:
    from .hlm_live_flat_position_reconcile_v1 import _utc_stamp as u

    return u()


def replay_archive_worker_accounting(worker_archive: dict[str, Any]) -> dict[str, Any]:
    """Replay archived fills through canonical ledger (fills unchanged)."""
    from .hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger

    fills: list[HlmSetupFill] = []
    for row in list(worker_archive.get("fills") or []):
        if not isinstance(row, dict):
            continue
        fee_raw = row.get("fee")
        fills.append(
            HlmSetupFill(
                hedge_setup_id=str(row.get("hedge_setup_id") or ""),
                symbol=str(row.get("symbol") or ""),
                execution_id=str(row.get("execution_id") or ""),
                order_id=row.get("order_id"),
                order_link_id=row.get("order_link_id"),
                timestamp=str(row.get("timestamp") or ""),
                side=str(row.get("side") or ""),
                position_idx=int(row.get("positionIdx") or row.get("position_idx") or 0),
                action=str(row.get("action") or ""),
                qty=Decimal(str(row.get("qty") or "0")),
                fill_price=Decimal(str(row.get("fill_price") or "0")),
                fee=_dec(fee_raw),
                fee_currency=str(row.get("fee_currency") or "USDT"),
                data_source=str(row.get("data_source") or "WORKER"),
            )
        )
    setup = str(worker_archive.get("fills", [{}])[0].get("hedge_setup_id") if worker_archive.get("fills") else "")
    sym = str(worker_archive.get("fills", [{}])[0].get("symbol") if worker_archive.get("fills") else "")
    if not setup and worker_archive.get("accounting"):
        setup = str(worker_archive["accounting"].get("hedge_setup_id") or "")
        sym = str(worker_archive["accounting"].get("symbol") or "")
    acct = replay_ledger(fills, hedge_setup_id=setup, symbol=sym, data_source="WORKER")
    return acct.to_dict()


def build_archive_fee_adjustment(
    *,
    ledger_execution_id: str,
    incremental_fee_usdt: Decimal,
    evidence: dict[str, Any],
    operator: str,
) -> dict[str, Any]:
    inc = incremental_fee_usdt.quantize(Decimal("0.00000001"))
    return {
        "ledger_execution_id": str(ledger_execution_id).strip(),
        "incremental_fee_usdt": format(inc, "f"),
        "evidence": dict(evidence or {}),
        "operator": str(operator or "")[:120],
        "recorded_at": _utc_stamp(),
    }


def apply_archive_fee_correction(
    archive_doc: dict[str, Any],
    adjustment: dict[str, Any],
    *,
    operator: str,
) -> dict[str, Any]:
    """
    Idempotent: add fee adjustment sidecar + recomputed accounting summary.

    Does not modify ``worker_trade_archive.fills``.
    """
    wa = archive_doc.get("worker_trade_archive")
    if not isinstance(wa, dict):
        return {"ok": False, "reason": "missing_worker_trade_archive"}
    leg_id = str(adjustment.get("ledger_execution_id") or "").strip()
    inc = _dec(adjustment.get("incremental_fee_usdt"))
    if not leg_id or inc is None or inc < 0:
        return {"ok": False, "reason": "invalid_adjustment"}
    fills = list(wa.get("fills") or [])
    if not any(str(f.get("execution_id") or "") == leg_id for f in fills if isinstance(f, dict)):
        return {"ok": False, "reason": "ledger_execution_id_not_in_archive_fills", "ledger_execution_id": leg_id}

    block = dict(archive_doc.get(_CORRECTION_KEY) or {})
    adjustments = list(block.get("adjustments") or [])
    for existing in adjustments:
        if str(existing.get("ledger_execution_id") or "") == leg_id:
            if str(existing.get("incremental_fee_usdt")) == format(inc, "f"):
                return {"ok": True, "skipped": "adjustment_already_recorded", "ledger_execution_id": leg_id}
            return {"ok": False, "reason": "conflicting_adjustment_for_leg", "ledger_execution_id": leg_id}

    base_acct = dict(wa.get("accounting") or {})
    original_fees = _dec(base_acct.get("fees_paid")) or Decimal("0")
    gross = _dec(base_acct.get("realized_gross_pnl")) or Decimal("0")
    funding = _dec(base_acct.get("funding_net")) or Decimal("0")
    corrected_fees = original_fees + inc
    net = gross - corrected_fees + funding

    adj_row = {**adjustment, "operator": operator, "recorded_at": adjustment.get("recorded_at") or _utc_stamp()}
    adjustments.append(adj_row)
    block["adjustments"] = adjustments[-20:]
    block["original_accounting_fees_paid"] = format(original_fees, "f")
    block["recomputed_accounting"] = {
        "fees_paid": format(corrected_fees, "f"),
        "realized_gross_pnl": format(gross, "f"),
        "net_pnl": format(net.quantize(Decimal("0.00000001")), "f"),
        "funding_net": format(funding, "f"),
    }
    block["last_operator"] = operator
    block["last_updated_at"] = _utc_stamp()
    archive_doc[_CORRECTION_KEY] = block
    return {
        "ok": True,
        "applied": True,
        "ledger_execution_id": leg_id,
        "incremental_fee_usdt": format(inc, "f"),
        "recomputed_accounting": block["recomputed_accounting"],
    }


def apply_archive_fee_correction_file(
    path: Path,
    adjustment: dict[str, Any],
    *,
    operator: str,
) -> dict[str, Any]:
    """Read-merge-write archive JSON with atomic replace."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    out = apply_archive_fee_correction(raw, adjustment, operator=operator)
    if not out.get("ok") or out.get("skipped"):
        return out
    tmp = path.with_suffix(path.suffix + ".fee_correction.tmp")
    tmp.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    import os

    os.replace(tmp, path)
    return out