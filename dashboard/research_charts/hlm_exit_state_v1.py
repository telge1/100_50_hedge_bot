"""Persisted simulated HLM exit levels (dev user_data only)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

_EXIT_STATUS_SIMULATION = "SIMULATION"
_EXIT_STATUS_REAL = "REAL"


def _state_path() -> Path:
    base = hlm_dev.resolve_hlm_sim_data_dir(Path(__file__).resolve().parent / "user_data")
    base.mkdir(parents=True, exist_ok=True)
    return base / "hlm_exit_levels.json"


@dataclass
class HlmExitLevelState:
    hedge_setup_id: str
    symbol: str
    long_tp_price: Decimal | None
    short_sl_price: Decimal | None
    applied_revision: str | None
    selected_exit: str | None = None
    initial_long_tp_price: Decimal | None = None
    short_tp_price: Decimal | None = None
    initial_short_tp_price: Decimal | None = None
    long_sl_price: Decimal | None = None
    dynamic_exits_armed: bool = False
    setup_completed: bool = False
    deferred_disabled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "hedge_setup_id": self.hedge_setup_id,
            "symbol": self.symbol,
            "long_tp_price": format(self.long_tp_price, "f") if self.long_tp_price is not None else None,
            "short_sl_price": format(self.short_sl_price, "f") if self.short_sl_price is not None else None,
            "long_sl_price": format(self.long_sl_price, "f") if self.long_sl_price is not None else None,
            "applied_revision": self.applied_revision,
            "exit_status": _EXIT_STATUS_SIMULATION,
            "selected_exit": self.selected_exit,
            "initial_long_tp_price": (
                format(self.initial_long_tp_price, "f") if self.initial_long_tp_price is not None else None
            ),
            "short_tp_price": format(self.short_tp_price, "f") if self.short_tp_price is not None else None,
            "initial_short_tp_price": (
                format(self.initial_short_tp_price, "f") if self.initial_short_tp_price is not None else None
            ),
            "dynamic_exits_armed": bool(self.dynamic_exits_armed),
            "setup_completed": bool(self.setup_completed),
            "deferred_disabled": bool(self.deferred_disabled),
        }


def _load_all() -> dict[str, dict[str, Any]]:
    path = _state_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _save_all(data: dict[str, dict[str, Any]]) -> None:
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    path = _state_path()
    assert_hlm_state_write_allowed(path)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _key(hedge_setup_id: str) -> str:
    return str(hedge_setup_id or "").strip()


def load_exit_state(hedge_setup_id: str, *, symbol: str) -> HlmExitLevelState | None:
    row = _load_all().get(_key(hedge_setup_id))
    if not row:
        return None
    if str(row.get("symbol") or "").upper() != str(symbol).upper():
        return None
    return HlmExitLevelState(
        hedge_setup_id=hedge_setup_id,
        symbol=str(symbol).upper(),
        long_tp_price=Decimal(str(row["long_tp_price"])) if row.get("long_tp_price") not in (None, "") else None,
        short_sl_price=Decimal(str(row["short_sl_price"])) if row.get("short_sl_price") not in (None, "") else None,
        long_sl_price=Decimal(str(row["long_sl_price"])) if row.get("long_sl_price") not in (None, "") else None,
        applied_revision=str(row.get("applied_revision") or "") or None,
        selected_exit=str(row.get("selected_exit") or "") or None,
        initial_long_tp_price=(
            Decimal(str(row["initial_long_tp_price"])) if row.get("initial_long_tp_price") not in (None, "") else None
        ),
        short_tp_price=Decimal(str(row["short_tp_price"])) if row.get("short_tp_price") not in (None, "") else None,
        initial_short_tp_price=(
            Decimal(str(row["initial_short_tp_price"])) if row.get("initial_short_tp_price") not in (None, "") else None
        ),
        dynamic_exits_armed=bool(row.get("dynamic_exits_armed")),
        setup_completed=bool(row.get("setup_completed")),
        deferred_disabled=bool(row.get("deferred_disabled")),
    )


def save_exit_state(state: HlmExitLevelState) -> HlmExitLevelState:
    data = _load_all()
    data[_key(state.hedge_setup_id)] = state.to_dict()
    _save_all(data)
    return state


def delete_exit_states_for_symbol(symbol: str) -> int:
    """Remove all persisted SIM exit rows for a symbol (setup rotation orphans)."""
    sym = str(symbol or "").upper()
    data = _load_all()
    removed = 0
    for key in list(data.keys()):
        row = data.get(key) or {}
        if str(row.get("symbol") or "").upper() != sym:
            continue
        del data[key]
        removed += 1
    if removed:
        _save_all(data)
    return removed


def init_real_exit_state_from_preview(preview: dict[str, Any]) -> HlmExitLevelState | None:
    """REAL Variant A: fresh exit lifecycle (does not inherit SIM setup_completed)."""
    from .hlm_direction_config_v1 import initial_tp_mapping_for_preview

    strat = preview.get("strategy") or {}
    mapping = initial_tp_mapping_for_preview(preview)
    price_key = str(mapping["strategy_price_key"])
    tp = strat.get(price_key)
    if tp in (None, ""):
        return None
    hedge_setup_id = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    symbol = str(preview.get("symbol") or "").upper()
    if not hedge_setup_id or not symbol:
        return None
    px = Decimal(str(tp))
    long_tp = px if price_key == "initial_long_tp_price" else None
    short_tp = px if price_key == "initial_short_tp_price" else None
    state = HlmExitLevelState(
        hedge_setup_id=hedge_setup_id,
        symbol=symbol,
        long_tp_price=long_tp,
        short_sl_price=None,
        applied_revision=str(preview.get("revision") or "") or None,
        initial_long_tp_price=long_tp,
        short_tp_price=short_tp,
        initial_short_tp_price=short_tp,
        dynamic_exits_armed=False,
        setup_completed=False,
        deferred_disabled=False,
    )
    data = _load_all()
    row = state.to_dict()
    row["exit_status"] = _EXIT_STATUS_REAL
    data[_key(hedge_setup_id)] = row
    _save_all(data)
    return state


def delete_exit_state(hedge_setup_id: str, *, symbol: str | None = None) -> bool:
    """Remove persisted SIM exit levels for a setup (manual lab reset)."""
    data = _load_all()
    key = _key(hedge_setup_id)
    row = data.get(key)
    if not row:
        return False
    if symbol and str(row.get("symbol") or "").upper() != str(symbol).upper():
        return False
    del data[key]
    _save_all(data)
    return True


def distance_pct(exit_price: Decimal | None, be_price: Decimal | None) -> Decimal | None:
    if exit_price is None or be_price is None or be_price <= 0:
        return None
    pct = ((exit_price / be_price) - Decimal("1")) * Decimal("100")
    return pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)