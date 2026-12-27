"""Persisted HLM exit levels (SIM/REAL JSON store; V2 authoritative)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
import os
from pathlib import Path
from typing import Any

from hlm.core.direction.profile import profile_for_side
from hlm.core.state_machine.session_primary_side import primary_side_from_session_doc

from .sim_data_paths import resolve_hlm_sim_data_dir


def _resolve_state_parent() -> Path:
    override = os.environ.get("HLM_EXIT_LEVEL_STATE_PARENT", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    repo = Path(__file__).resolve().parents[4]
    default = repo / "dashboard" / "research_charts" / "user_data"
    return resolve_hlm_sim_data_dir(default)

_EXIT_STATUS_SIMULATION = "SIMULATION"
_EXIT_STATUS_REAL = "REAL"


def _state_path() -> Path:
    base = _resolve_state_parent()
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
    dynamic_exits_armed: bool = False
    setup_completed: bool = False
    deferred_disabled: bool = False
    initial_short_tp_price: Decimal | None = None
    short_tp_price: Decimal | None = None
    long_sl_price: Decimal | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "hedge_setup_id": self.hedge_setup_id,
            "symbol": self.symbol,
            "long_tp_price": format(self.long_tp_price, "f") if self.long_tp_price is not None else None,
            "short_sl_price": format(self.short_sl_price, "f") if self.short_sl_price is not None else None,
            "applied_revision": self.applied_revision,
            "exit_status": _EXIT_STATUS_SIMULATION,
            "selected_exit": self.selected_exit,
            "initial_long_tp_price": (
                format(self.initial_long_tp_price, "f") if self.initial_long_tp_price is not None else None
            ),
            "dynamic_exits_armed": bool(self.dynamic_exits_armed),
            "setup_completed": bool(self.setup_completed),
            "deferred_disabled": bool(self.deferred_disabled),
            "initial_short_tp_price": (
                format(self.initial_short_tp_price, "f")
                if self.initial_short_tp_price is not None else None
            ),
            "short_tp_price": (
                format(self.short_tp_price, "f")
                if self.short_tp_price is not None else None
            ),
            "long_sl_price": (
                format(self.long_sl_price, "f")
                if self.long_sl_price is not None else None
            ),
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




def _assert_hlm_state_write_allowed(target: Path) -> None:
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        return
    if os.environ.get("HLM_TEST_ALLOW_PROD_WRITE", "").strip() == "1":
        return
    resolved = target.resolve()
    prod = Path(__file__).resolve().parents[4] / "dashboard" / "research_charts" / "user_data"
    try:
        resolved.relative_to(prod.resolve())
    except ValueError:
        return
    iso = os.environ.get("HLM_TEST_ISOLATION_ROOT", "").strip()
    if iso:
        try:
            resolved.relative_to(Path(iso).resolve())
            return
        except ValueError:
            pass
    raise RuntimeError(f"hlm_test_isolation: forbidden production state write: {resolved}")


def _save_all(data: dict[str, dict[str, Any]]) -> None:
    path = _state_path()
    _assert_hlm_state_write_allowed(path)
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
        applied_revision=str(row.get("applied_revision") or "") or None,
        selected_exit=str(row.get("selected_exit") or "") or None,
        initial_long_tp_price=(
            Decimal(str(row["initial_long_tp_price"])) if row.get("initial_long_tp_price") not in (None, "") else None
        ),
        dynamic_exits_armed=bool(row.get("dynamic_exits_armed")),
        setup_completed=bool(row.get("setup_completed")),
        deferred_disabled=bool(row.get("deferred_disabled")),
        initial_short_tp_price=(
            Decimal(str(row["initial_short_tp_price"]))
            if row.get("initial_short_tp_price") not in (None, "") else None
        ),
        short_tp_price=(
            Decimal(str(row["short_tp_price"]))
            if row.get("short_tp_price") not in (None, "") else None
        ),
        long_sl_price=(
            Decimal(str(row["long_sl_price"]))
            if row.get("long_sl_price") not in (None, "") else None
        ),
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
    strat = preview.get("strategy") or {}
    profile = profile_for_side(primary_side_from_session_doc(preview))
    tp = strat.get(profile.initial_tp_strategy_price_key)
    if tp in (None, ""):
        return None
    hedge_setup_id = str(preview.get("hedge_setup_id") or "").replace("-live", "")
    symbol = str(preview.get("symbol") or "").upper()
    if not hedge_setup_id or not symbol:
        return None
    state = HlmExitLevelState(
        hedge_setup_id=hedge_setup_id,
        symbol=symbol,
        long_tp_price=None if profile.is_short_primary() else Decimal(str(tp)),
        short_tp_price=Decimal(str(tp)) if profile.is_short_primary() else None,
        short_sl_price=None,
        applied_revision=str(preview.get("revision") or "") or None,
        initial_long_tp_price=None if profile.is_short_primary() else Decimal(str(tp)),
        initial_short_tp_price=Decimal(str(tp)) if profile.is_short_primary() else None,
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