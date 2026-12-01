"""Persisted HLM exit order sync metadata (dev user_data)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

ExecutionMode = str  # DRY_RUN


@dataclass
class ExitLegOrderRecord:
    hedge_setup_id: str
    symbol: str
    leg: str
    sync_status: str
    order_id: str | None = None
    confirmed_price: str | None = None
    qty: str | None = None
    position_idx: int | None = None
    last_error: str | None = None
    last_action: str | None = None
    updated_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "hedge_setup_id": self.hedge_setup_id,
            "symbol": self.symbol,
            "leg": self.leg,
            "sync_status": self.sync_status,
            "order_id": self.order_id,
            "confirmed_price": self.confirmed_price,
            "qty": self.qty,
            "position_idx": self.position_idx,
            "last_error": self.last_error,
            "last_action": self.last_action,
            "updated_at": self.updated_at,
        }


def _path() -> Path:
    base = hlm_dev.resolve_hlm_sim_data_dir(Path(__file__).resolve().parent / "user_data")
    base.mkdir(parents=True, exist_ok=True)
    return base / "hlm_exit_orders.json"


def _load_all() -> dict[str, Any]:
    path = _path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _save_all(data: dict[str, Any]) -> None:
    _path().write_text(json.dumps(data, indent=2), encoding="utf-8")


def _row_key(setup_id: str, leg: str) -> str:
    return f"{setup_id}:{leg}"


def load_leg_record(setup_id: str, *, symbol: str, leg: str) -> ExitLegOrderRecord | None:
    row = _load_all().get(_row_key(setup_id, leg))
    if not row:
        return None
    if str(row.get("symbol") or "").upper() != str(symbol).upper():
        return None
    return ExitLegOrderRecord(
        hedge_setup_id=setup_id,
        symbol=str(symbol).upper(),
        leg=leg,
        sync_status=str(row.get("sync_status") or "UNKNOWN"),
        order_id=row.get("order_id"),
        confirmed_price=row.get("confirmed_price"),
        qty=row.get("qty"),
        position_idx=row.get("position_idx"),
        last_error=row.get("last_error"),
        last_action=row.get("last_action"),
        updated_at=row.get("updated_at"),
    )


def save_leg_record(rec: ExitLegOrderRecord) -> ExitLegOrderRecord:
    data = _load_all()
    data[_row_key(rec.hedge_setup_id, rec.leg)] = rec.to_dict()
    _save_all(data)
    return rec