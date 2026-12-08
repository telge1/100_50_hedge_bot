"""HLM F0 — isolated manual fill simulation lab (prepare-only, no exchange writes)."""

from __future__ import annotations

import json
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_exit_execution_gate_v1 import assert_exit_exchange_writes_forbidden
from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT, HlmHedgeValidationError
from .hlm_hedge_targets_v1 import (
    emergency_hedge_qty,
    initial_hedge_qty,
    partial_close_25_qty,
    re_hedge_target_qty,
    round_qty,
)
from .hlm_instrument_precision_v1 import get_instrument_meta, round_trade_price
from .hlm_position_model_v1 import (
    BIAS_LONG,
    DATA_SOURCE_SIMULATION,
    HlmPositionLeg,
    HlmPositionSnapshot,
    SNAPSHOT_ACTIVE,
    SNAPSHOT_INACTIVE,
    compute_unrealised_long_pnl,
    compute_unrealised_short_pnl,
    utc_now_iso,
)
from .hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from .hlm_live_qty_state_v1 import resolve_action_qty
from .hlm_live_v1_policy_v1 import v1_user_policy_enabled
from .hlm_setup_actions_v1 import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    RE_HEDGE_50,
)
from .hlm_setup_ledger_v1 import HlmAccountingState, HlmSetupFill, apply_fill, replay_ledger

SIM_MODE = "MANUAL_LAB"
DATA_SOURCE = "SIMULATION"
EXEC_SIM_FILLED = "SIM_FILLED"

_HEDGE_TO_LEDGER: dict[str, str] = {
    "main_long_open": MAIN_LONG_OPEN,
    "hedge_open_50": HEDGE_OPEN_50,
    "hedge_close_25": HEDGE_CLOSE_25,
    "hedge_close_rest": HEDGE_CLOSE_REST,
    "re_hedge_50": RE_HEDGE_50,
    "combined_tp": "LONG_TP_SIM",
    "emergency_exit": "EMERGENCY_EXIT_SIM",
}

_REPEAT_PAIR_ACTIONS = frozenset({"hedge_close_25", "re_hedge_50"})

# Test hook: monkeypatch module attribute `_LAB_DIR_FN` to override sim storage dir.
_LAB_DIR_FN: Any | None = None


@dataclass
class SimLabBundle:
    symbol: str
    hedge_setup_id: str
    sim_setup_id: str
    fills: list[HlmSetupFill] = field(default_factory=list)
    mark_price: Decimal | None = None
    pending_entry: dict[str, Any] | None = None
    order_intent_log: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    line_fills: dict[str, str] = field(default_factory=dict)

    @property
    def accounting(self) -> HlmAccountingState:
        if not self.fills:
            st = replay_ledger([], hedge_setup_id=self.sim_setup_id, symbol=self.symbol, data_source=DATA_SOURCE)
            st.accounting_status = "ok"
            return st
        return replay_ledger(self.fills, hedge_setup_id=self.sim_setup_id, symbol=self.symbol, data_source=DATA_SOURCE)


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _lab_dir() -> Path:
    if callable(_LAB_DIR_FN):
        return Path(_LAB_DIR_FN())
    from .hlm_panel_state_v1 import _state_path

    base = _state_path().parent / "sim_lab"
    base.mkdir(parents=True, exist_ok=True)
    return base


def sim_setup_id(chart_setup_id: str, symbol: str) -> str:
    sym = symbol.upper()
    base = chart_setup_id or f"hlm-{sym.lower()}"
    return f"{base}-manual-sim"


def _lab_path(sim_id: str, symbol: str) -> Path:
    safe = f"{symbol.upper()}_{sim_id}".replace("/", "_")
    return _lab_dir() / f"{safe}.json"


def _reset_tombstone_path(sim_id: str, symbol: str) -> Path:
    safe = f"{symbol.upper()}_{sim_id}".replace("/", "_")
    return _lab_dir() / f"{safe}.reset"


def manual_sim_reset_pending(*, symbol: str, hedge_setup_id: str | None) -> bool:
    """True after explicit Reset Simulation — suppress dev scenario fallback until new SIM activity."""
    if not hlm_dev.sim_mode_enabled():
        return False
    sym = symbol.upper()
    sid = sim_setup_id(hedge_setup_id or f"hlm-{sym.lower()}", sym)
    return _reset_tombstone_path(sid, sym).is_file()


def _assert_sim_lab_write_allowed(path: Path) -> None:
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)


def clear_manual_sim_reset(*, symbol: str, hedge_setup_id: str) -> None:
    sym = symbol.upper()
    sid = sim_setup_id(hedge_setup_id, sym)
    path = _reset_tombstone_path(sid, sym)
    if path.is_file():
        _assert_sim_lab_write_allowed(path)
        path.unlink()


def _mark_manual_sim_reset(*, symbol: str, hedge_setup_id: str) -> None:
    sym = symbol.upper()
    sid = sim_setup_id(hedge_setup_id, sym)
    rt = _reset_tombstone_path(sid, sym)
    _assert_sim_lab_write_allowed(rt)
    rt.write_text(json.dumps({"reset_at": _utc()}), encoding="utf-8")


def load_bundle(*, symbol: str, hedge_setup_id: str | None) -> SimLabBundle | None:
    if not hlm_dev.sim_mode_enabled():
        return None
    sym = symbol.upper()
    sid = sim_setup_id(hedge_setup_id or f"hlm-{sym.lower()}", sym)
    path = _lab_path(sid, sym)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    fills: list[HlmSetupFill] = []
    for row in raw.get("fills") or []:
        fills.append(
            HlmSetupFill(
                hedge_setup_id=sid,
                symbol=sym,
                execution_id=str(row["execution_id"]),
                order_id=row.get("order_id"),
                order_link_id=row.get("order_link_id"),
                timestamp=str(row.get("timestamp") or ""),
                side=str(row.get("side") or ""),
                position_idx=int(row.get("positionIdx") or row.get("position_idx") or 0),
                action=str(row["action"]),
                qty=Decimal(str(row["qty"])),
                fill_price=Decimal(str(row["fill_price"])),
                fee=Decimal(str(row["fee"])) if row.get("fee") is not None else None,
                fee_currency=str(row.get("fee_currency") or "USDT"),
                data_source=DATA_SOURCE,
            )
        )
    mark = Decimal(str(raw["mark_price"])) if raw.get("mark_price") else None
    return SimLabBundle(
        symbol=sym,
        hedge_setup_id=str(raw.get("hedge_setup_id") or hedge_setup_id or ""),
        sim_setup_id=sid,
        fills=fills,
        mark_price=mark,
        pending_entry=raw.get("pending_entry"),
        order_intent_log=list(raw.get("order_intent_log") or []),
        history=list(raw.get("history") or []),
        line_fills=dict(raw.get("line_fills") or {}),
    )


def save_bundle(bundle: SimLabBundle) -> None:
    clear_manual_sim_reset(symbol=bundle.symbol, hedge_setup_id=bundle.hedge_setup_id)
    path = _lab_path(bundle.sim_setup_id, bundle.symbol)
    payload = {
        "simulation_mode": SIM_MODE,
        "data_source": DATA_SOURCE,
        "order_execution_disabled": True,
        "hedge_setup_id": bundle.hedge_setup_id,
        "sim_setup_id": bundle.sim_setup_id,
        "symbol": bundle.symbol,
        "mark_price": format(bundle.mark_price, "f") if bundle.mark_price is not None else None,
        "pending_entry": bundle.pending_entry,
        "fills": [f.to_dict() for f in bundle.fills],
        "order_intent_log": bundle.order_intent_log,
        "history": bundle.history,
        "line_fills": bundle.line_fills,
        "updated_at": _utc(),
    }
    _assert_sim_lab_write_allowed(path)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def ensure_bundle(*, symbol: str, hedge_setup_id: str) -> SimLabBundle:
    b = load_bundle(symbol=symbol, hedge_setup_id=hedge_setup_id)
    if b:
        return b
    sym = symbol.upper()
    sid = sim_setup_id(hedge_setup_id, sym)
    return SimLabBundle(symbol=sym, hedge_setup_id=hedge_setup_id, sim_setup_id=sid)


def purge_sim_lab_artifacts_for_symbol(symbol: str) -> int:
    """Remove orphaned manual-sim lab JSON for a symbol (keep ``.reset`` tombstones)."""
    sym = symbol.upper()
    n = 0
    for path in _lab_dir().glob(f"{sym}_*"):
        if path.suffix != ".json":
            continue
        try:
            path.unlink()
            n += 1
        except OSError:
            continue
    return n


def reset_bundle(*, symbol: str, hedge_setup_id: str, mark_idle: bool = False) -> None:
    sid = sim_setup_id(hedge_setup_id, symbol)
    sym = symbol.upper()
    path = _lab_path(sid, sym)
    if path.is_file():
        path.unlink()
    if mark_idle:
        _mark_manual_sim_reset(symbol=sym, hedge_setup_id=hedge_setup_id)
    else:
        clear_manual_sim_reset(symbol=sym, hedge_setup_id=hedge_setup_id)


def manual_lab_engaged(bundle: SimLabBundle | None) -> bool:
    return bundle is not None and (bool(bundle.fills) or bundle.pending_entry is not None)


def lab_active(bundle: SimLabBundle | None) -> bool:
    return manual_lab_engaged(bundle) or (bundle is not None and path_exists(bundle))


def path_exists(bundle: SimLabBundle) -> bool:
    return _lab_path(bundle.sim_setup_id, bundle.symbol).is_file()


def _qty_step(symbol: str) -> Decimal | None:
    meta = get_instrument_meta(symbol, allow_fetch=False)
    if not meta:
        return None
    try:
        return Decimal(str(meta.get("qty_step") or "0"))
    except Exception:
        return None


def sim_hedge_close_25_confirmed_in_cycle(fills: list[HlmSetupFill]) -> bool:
    """True if the current open-hedge cycle has a simulated HEDGE_CLOSE_25 fill."""
    confirmed = False
    for fill in fills:
        action = fill.action
        if action in (HEDGE_OPEN_50, RE_HEDGE_50):
            confirmed = False
        elif action == HEDGE_CLOSE_25:
            confirmed = True
    return confirmed


def _live_snap_for_sim_qty(
    *,
    symbol: str,
    accounting: HlmAccountingState,
    fills: list[HlmSetupFill],
) -> LiveExchangeSnapshot:
    q0 = accounting.original_main_position_qty or Decimal("0")
    return LiveExchangeSnapshot(
        symbol=symbol.upper(),
        data_source=DATA_SOURCE,
        variant="B",
        long_qty=accounting.long_qty,
        short_qty=accounting.short_qty,
        long_avg=accounting.long_avg,
        short_avg=accounting.short_avg,
        planned_q0=q0,
        open_orders=[],
        hedge_close_25_fill_confirmed=sim_hedge_close_25_confirmed_in_cycle(fills),
    )


def _side_for_action(ledger_action: str) -> tuple[str, int]:
    if ledger_action in (MAIN_LONG_OPEN,):
        return "Buy", 1
    if ledger_action in (HEDGE_OPEN_50, RE_HEDGE_50):
        return "Sell", 2
    if ledger_action in (HEDGE_CLOSE_25, HEDGE_CLOSE_REST, HEDGE_FINAL_CLOSE):
        return "Buy", 2
    if ledger_action == "LONG_TP_SIM":
        return "Sell", 1
    if ledger_action == "EMERGENCY_EXIT_SIM":
        return "Buy", 2
    raise HlmHedgeValidationError(f"unsupported ledger action {ledger_action}")


def resolve_canonical_qty(
    *,
    hedge_action: str,
    accounting: HlmAccountingState,
    symbol: str,
    qty_override: Decimal | None,
    partial: bool,
    trigger_direction: str | None = None,
    sim_fills: list[HlmSetupFill] | None = None,
) -> Decimal:
    step = _qty_step(symbol)
    q0 = accounting.original_main_position_qty
    if hedge_action == "main_long_open":
        if qty_override is None or qty_override <= 0:
            raise HlmHedgeValidationError("long entry qty required")
        return round_qty(qty_override, step=step)
    if q0 is None or q0 <= 0:
        raise HlmHedgeValidationError("Q0 missing — open long first")
    if hedge_action == "hedge_open_50":
        if accounting.long_qty <= 0:
            raise HlmHedgeValidationError("no long position")
        if accounting.short_qty > 0:
            raise HlmHedgeValidationError("short already open for initial hedge")
        return initial_hedge_qty(q0, step=step)
    if hedge_action == "hedge_close_25":
        need = partial_close_25_qty(q0, step=step)
        if accounting.short_qty < need:
            raise HlmHedgeValidationError("insufficient short for 25pp close")
        if partial and qty_override is not None:
            if qty_override >= need:
                raise HlmHedgeValidationError("partial must be less than full 25pp qty")
            return round_qty(qty_override, step=step)
        return need
    if hedge_action == "hedge_close_rest":
        if not v1_user_policy_enabled():
            raise HlmHedgeValidationError("KI-003: Close Rest priority not approved — blocked")
        direction = (trigger_direction or "").strip().lower()
        if not direction:
            raise HlmHedgeValidationError("trigger_direction required for hedge_close_rest")
        snap = _live_snap_for_sim_qty(symbol=symbol, accounting=accounting, fills=list(sim_fills or []))
        res = resolve_action_qty(
            hedge_action="hedge_close_rest",
            trigger_direction=direction,
            snap=snap,
        )
        if not res.ok:
            if res.error == "KI-003_blocked":
                raise HlmHedgeValidationError("KI-003: Close Rest priority not approved — blocked")
            raise HlmHedgeValidationError(str(res.error or "close_rest blocked"))
        return res.qty
    if hedge_action == "re_hedge_50":
        qty = re_hedge_target_qty(q0, accounting.short_qty, step=step)
        if qty <= 0:
            raise HlmHedgeValidationError("re-hedge not needed at current short size")
        if partial and qty_override is not None:
            if qty_override >= qty:
                raise HlmHedgeValidationError("partial must be less than re-hedge target")
            return round_qty(qty_override, step=step)
        return qty
    if hedge_action == "combined_tp":
        if accounting.long_qty <= 0:
            raise HlmHedgeValidationError("no long for TP sim")
        full = accounting.long_qty
        if partial and qty_override is not None:
            return round_qty(min(qty_override, full), step=step)
        return full
    if hedge_action == "emergency_exit":
        gap = emergency_hedge_qty(accounting.long_qty, accounting.short_qty, step=step)
        if gap <= 0:
            raise HlmHedgeValidationError("emergency hedge gap zero")
        return gap
    raise HlmHedgeValidationError(f"unknown hedge_action {hedge_action!r}")


def validate_line_simulation(
    *,
    hedge_action: str,
    execution_status: str,
    repeat_pair: bool,
    accounting: HlmAccountingState,
) -> None:
    if execution_status == EXEC_SIM_FILLED and not (repeat_pair and hedge_action in _REPEAT_PAIR_ACTIONS):
        raise HlmHedgeValidationError("line already SIM_FILLED (one-shot)")
    if hedge_action == "main_long_open" and accounting.long_qty > 0:
        raise HlmHedgeValidationError("long position already open")
    if hedge_action != "main_long_open" and accounting.long_qty <= 0 and hedge_action not in ("combined_tp",):
        if hedge_action not in ("hedge_open_50", "re_hedge_50", "emergency_exit"):
            raise HlmHedgeValidationError("long required before this action")


def _snapshot_from_accounting(
    bundle: SimLabBundle,
    acct: HlmAccountingState,
) -> HlmPositionSnapshot:
    sym = bundle.symbol
    mark = bundle.mark_price or Decimal("0")
    if mark <= 0 and acct.long_avg:
        mark = acct.long_avg
    long_leg = None
    short_leg = None
    if acct.long_qty > 0 and acct.long_avg is not None:
        up = compute_unrealised_long_pnl(size=acct.long_qty, avg_price=acct.long_avg, mark_price=mark)
        long_leg = HlmPositionLeg(
            symbol=sym,
            side="Buy",
            position_idx=1,
            size=acct.long_qty,
            avg_price=acct.long_avg,
            unrealised_pnl=up,
            position_value=(acct.long_qty * mark).quantize(Decimal("0.000001")),
            take_profit=None,
            stop_loss=None,
            updated_time=None,
        )
    if acct.short_qty > 0 and acct.short_avg is not None:
        up = compute_unrealised_short_pnl(size=acct.short_qty, avg_price=acct.short_avg, mark_price=mark)
        short_leg = HlmPositionLeg(
            symbol=sym,
            side="Sell",
            position_idx=2,
            size=acct.short_qty,
            avg_price=acct.short_avg,
            unrealised_pnl=up,
            position_value=(acct.short_qty * mark).quantize(Decimal("0.000001")),
            take_profit=None,
            stop_loss=None,
            updated_time=None,
        )
    status = SNAPSHOT_ACTIVE if (long_leg or short_leg) else SNAPSHOT_INACTIVE
    gross = (long_leg.unrealised_pnl or Decimal("0")) if long_leg else Decimal("0")
    if short_leg:
        gross += short_leg.unrealised_pnl or Decimal("0")
    return HlmPositionSnapshot(
        hedge_setup_id=bundle.sim_setup_id,
        symbol=sym,
        data_source=DATA_SOURCE_SIMULATION,
        bias=BIAS_LONG,
        snapshot_timestamp=utc_now_iso(),
        long_position=long_leg,
        short_position=short_leg,
        mark_price=mark if mark > 0 else None,
        original_main_position_qty=acct.original_main_position_qty,
        snapshot_status=status,
        hedge_ratio_pct=None,
        gross_unrealised_pnl=gross,
        realized_pnl_included=acct.realized_gross_pnl,
    )


def _ledger_action_for_hedge(hedge_action: str) -> str:
    la = _HEDGE_TO_LEDGER.get(hedge_action)
    if not la:
        raise HlmHedgeValidationError(f"cannot simulate action {hedge_action!r}")
    return la


def _apply_sim_fill_to_ledger(
    bundle: SimLabBundle,
    fill: HlmSetupFill,
) -> HlmAccountingState:
    """Same idempotent ledger path as worker end-state (replay_ledger)."""
    for existing in bundle.fills:
        if existing.execution_id == fill.execution_id:
            raise HlmHedgeValidationError("duplicate synthetic execution_id")
    if fill.action == "LONG_TP_SIM":
        fill = HlmSetupFill(
            hedge_setup_id=fill.hedge_setup_id,
            symbol=fill.symbol,
            execution_id=fill.execution_id,
            order_id=fill.order_id,
            order_link_id=fill.order_link_id,
            timestamp=fill.timestamp,
            side=fill.side,
            position_idx=1,
            action=MAIN_LONG_CLOSE,
            qty=fill.qty,
            fill_price=fill.fill_price,
            fee=fill.fee,
            fee_currency=fill.fee_currency,
            data_source=DATA_SOURCE,
        )
    elif fill.action == "EMERGENCY_EXIT_SIM":
        fill = HlmSetupFill(
            hedge_setup_id=fill.hedge_setup_id,
            symbol=fill.symbol,
            execution_id=fill.execution_id,
            order_id=fill.order_id,
            order_link_id=fill.order_link_id,
            timestamp=fill.timestamp,
            side="Sell",
            position_idx=2,
            action=HEDGE_OPEN_50,
            qty=fill.qty,
            fill_price=fill.fill_price,
            fee=fill.fee,
            fee_currency=fill.fee_currency,
            data_source=DATA_SOURCE,
        )
    bundle.fills.append(fill)
    return replay_ledger(bundle.fills, hedge_setup_id=bundle.sim_setup_id, symbol=bundle.symbol, data_source=DATA_SOURCE)


def ingest_manual_sim_fill(
    *,
    bundle: SimLabBundle,
    hedge_action: str,
    fill_price: Decimal,
    qty: Decimal | None,
    partial: bool,
    drawing_id: str | None,
    line_price: Decimal | None,
    line_execution_status: str = EXECUTION_STATUS_DRAFT,
    repeat_pair: bool = False,
    trigger_direction: str | None = None,
) -> dict[str, Any]:
    assert_exit_exchange_writes_forbidden()
    acct = bundle.accounting
    validate_line_simulation(
        hedge_action=hedge_action,
        execution_status=line_execution_status,
        repeat_pair=repeat_pair or hedge_action in _REPEAT_PAIR_ACTIONS,
        accounting=acct,
    )
    ledger_action = _ledger_action_for_hedge(hedge_action)
    try:
        px = round_trade_price(bundle.symbol, fill_price)
    except ValueError as exc:
        raise HlmHedgeValidationError(str(exc)) from exc
    qty_f = resolve_canonical_qty(
        hedge_action=hedge_action,
        accounting=acct,
        symbol=bundle.symbol,
        qty_override=qty,
        partial=partial,
        trigger_direction=trigger_direction,
        sim_fills=bundle.fills,
    )
    side, idx = _side_for_action(ledger_action)
    exec_id = f"sim-{secrets.token_hex(8)}"
    order_id = f"sim-ord-{uuid.uuid4().hex[:12]}"
    be_before = None
    from .hlm_combined_be_v1 import compute_combined_be

    snap_before = _snapshot_from_accounting(bundle, acct)
    be_b = compute_combined_be(acct, snap_before, calculated_at=_utc())
    if be_b.price is not None:
        be_before = format(be_b.price, "f")

    fill = HlmSetupFill(
        hedge_setup_id=bundle.sim_setup_id,
        symbol=bundle.symbol,
        execution_id=exec_id,
        order_id=order_id,
        order_link_id=f"hlm-sim:{bundle.sim_setup_id}:{hedge_action}",
        timestamp=_utc(),
        side=side,
        position_idx=idx,
        action=ledger_action if ledger_action not in ("LONG_TP_SIM", "EMERGENCY_EXIT_SIM") else ledger_action,
        qty=qty_f,
        fill_price=px,
        fee=None,
        fee_currency="USDT",
        data_source=DATA_SOURCE,
    )
    try:
        acct_after = _apply_sim_fill_to_ledger(bundle, fill)
    except ValueError as exc:
        raise HlmHedgeValidationError(str(exc)) from exc

    bundle.mark_price = bundle.mark_price or px
    if drawing_id:
        bundle.line_fills[drawing_id] = exec_id

    snap = _snapshot_from_accounting(bundle, acct_after)
    be_a = compute_combined_be(acct_after, snap, calculated_at=_utc())
    exit_prepare = plan_dynamic_be_exit_sync(
        symbol=bundle.symbol,
        setup_id=bundle.sim_setup_id,
        accounting=acct_after,
        position_snapshot=snap,
        calculated_at=_utc(),
        exit_levels=None,
        existing_legs={},
    )
    intent = {
        "ts": _utc(),
        "action": hedge_action,
        "ledger_action": fill.action if fill.action not in ("LONG_TP_SIM",) else "MAIN_LONG_CLOSE",
        "status": "SIM",
        "fill_execution_id": exec_id,
        "exit_prepare_status": exit_prepare.get("status"),
        "notes": [f"{hedge_action} FILLED (SIM)"],
    }
    bundle.order_intent_log.append(intent)

    hist = {
        "timestamp": fill.timestamp,
        "action": hedge_action,
        "simulated_fill_price": format(px, "f"),
        "fill_qty": format(qty_f, "f"),
        "execution_id": exec_id,
        "long_size_after": format(acct_after.long_qty, "f"),
        "short_size_after": format(acct_after.short_qty, "f"),
        "short_avg_after": format(acct_after.short_avg, "f") if acct_after.short_avg else None,
        "long_avg_after": format(acct_after.long_avg, "f") if acct_after.long_avg else None,
        "realized_gross_after": format(acct_after.realized_gross_pnl, "f"),
        "fees_paid_after": format(acct_after.fees_paid, "f"),
        "combined_be_before": be_before,
        "combined_be_after": format(be_a.price, "f") if be_a.price else None,
        "line_price": format(line_price, "f") if line_price is not None else None,
        "data_source": DATA_SOURCE,
        "fill_label": "SIMULATED",
    }
    bundle.history.append(hist)
    save_bundle(bundle)

    return {
        "ok": True,
        "simulation_mode": SIM_MODE,
        "data_source": DATA_SOURCE,
        "order_execution_disabled": True,
        "history_entry": hist,
        "accounting": acct_after.to_dict(),
        "combined_be": be_a.to_dict(),
        "exit_prepare": exit_prepare,
        "order_intent": intent,
        "next_line_status": (
            EXECUTION_STATUS_DRAFT if hedge_action in _REPEAT_PAIR_ACTIONS else EXEC_SIM_FILLED
        ),
    }


def estimate_entry(*, symbol: str, qty: Decimal, price: Decimal) -> dict[str, Any]:
    sym = symbol.upper()
    step = _qty_step(sym)
    q = round_qty(qty, step=step)
    if q <= 0:
        raise HlmHedgeValidationError("invalid qty")
    if price <= 0:
        raise HlmHedgeValidationError("price required")
    try:
        px = round_trade_price(sym, price)
    except ValueError as exc:
        raise HlmHedgeValidationError(str(exc)) from exc
    notional = (q * px).quantize(Decimal("0.00000001"))
    fee = (notional * Decimal("0.00055")).quantize(Decimal("0.00000001"))
    input_raw = format(price, "f")
    normalized = format(px, "f") != input_raw
    return {
        "ok": True,
        "symbol": sym,
        "qty": format(q, "f"),
        "order_price": format(px, "f"),
        "input_price": input_raw,
        "price_normalized": normalized,
        "estimated_notional": format(notional, "f"),
        "estimated_fee": format(fee, "f"),
        "fee_note": "estimate (taker 0.00055)",
    }


def projected_be_with_initial_hedge(
    *,
    symbol: str,
    setup_id: str,
    long_qty: Decimal,
    long_price: Decimal,
    hedge_open_price: Decimal,
) -> dict[str, Any]:
    """Projected combined BE after long + initial 50% hedge (not persisted)."""
    sym = symbol.upper()
    step = _qty_step(sym)
    hqty = initial_hedge_qty(long_qty, step=step)
    if hqty <= 0:
        return {"ok": False, "reason": "hedge_qty_zero"}
    from .hlm_combined_be_v1 import compute_combined_be
    from .hlm_setup_ledger_v1 import replay_ledger

    fills = [
        HlmSetupFill(
            hedge_setup_id=setup_id,
            symbol=sym,
            execution_id="proj-long",
            order_id=None,
            order_link_id=None,
            timestamp=_utc(),
            side="Buy",
            position_idx=1,
            action=MAIN_LONG_OPEN,
            qty=long_qty,
            fill_price=long_price,
            fee=None,
            fee_currency="USDT",
            data_source=DATA_SOURCE,
        ),
        HlmSetupFill(
            hedge_setup_id=setup_id,
            symbol=sym,
            execution_id="proj-short",
            order_id=None,
            order_link_id=None,
            timestamp=_utc(),
            side="Sell",
            position_idx=2,
            action=HEDGE_OPEN_50,
            qty=hqty,
            fill_price=hedge_open_price,
            fee=None,
            fee_currency="USDT",
            data_source=DATA_SOURCE,
        ),
    ]
    acct = replay_ledger(fills, hedge_setup_id=setup_id, symbol=sym, data_source=DATA_SOURCE)
    be = compute_combined_be(acct, None, calculated_at=_utc())
    if be.price is None:
        return {"ok": False, "reason": f"be_{be.calculation_status}"}
    return {
        "ok": True,
        "price": format(be.price, "f"),
        "hedge_qty": format(hqty, "f"),
        "calculation_status": be.calculation_status,
        "kind": "PROJECTED",
    }


def _market_entry_reference_price(symbol: str) -> Decimal | None:
    from .hlm_instrument_precision_v1 import fetch_linear_last_price_public

    return fetch_linear_last_price_public(symbol.upper())


def prepare_entry(
    bundle: SimLabBundle,
    *,
    order_type: Literal["Market", "Limit"],
    qty: Decimal,
    limit_price: Decimal | None,
    assumed_fill_price: Decimal | None,
) -> dict[str, Any]:
    assert_exit_exchange_writes_forbidden()
    sym = bundle.symbol
    if order_type == "Market":
        raw_assumed = assumed_fill_price
        if raw_assumed is None:
            raw_assumed = _market_entry_reference_price(sym)
        if raw_assumed is None:
            raise HlmHedgeValidationError("reference_price_missing")
    else:
        raw_assumed = limit_price or assumed_fill_price
        if raw_assumed is None:
            raise HlmHedgeValidationError("fill/limit price required")
    est = estimate_entry(symbol=sym, qty=qty, price=raw_assumed)
    q = Decimal(str(est["qty"]))
    px = Decimal(str(est["order_price"]))
    notional = Decimal(str(est["estimated_notional"]))
    fee = Decimal(str(est["estimated_fee"]))
    # New prepare cycle: ledger must not carry prior sim fills (State A isolation).
    bundle.fills = []
    bundle.history = []
    bundle.line_fills = {}
    bundle.order_intent_log = []
    bundle.mark_price = None
    bundle.pending_entry = {
        "order_type": order_type,
        "qty": format(q, "f"),
        "limit_price": format(px, "f") if order_type == "Limit" else None,
        "assumed_fill_price": format(px, "f"),
        "input_price": est["input_price"],
        "price_normalized": est["price_normalized"],
        "estimated_notional": format(notional, "f"),
        "estimated_fee": format(fee, "f"),
        "fee_note": est["fee_note"],
        "status": "PREPARED_SIM",
    }
    save_bundle(bundle)
    meta = get_instrument_meta(sym, allow_fetch=True) or get_instrument_meta(sym, allow_fetch=False) or {}
    return {
        "ok": True,
        "success": True,
        "pending_entry": bundle.pending_entry,
        "instrument": meta,
        "simulation_mode": SIM_MODE,
        "price_normalized": est["price_normalized"],
        "message": "Prepared successfully (SIM)" if not est["price_normalized"] else "Prepared — price rounded to tick (SIM)",
    }


def simulate_entry_fill(bundle: SimLabBundle) -> dict[str, Any]:
    if not bundle.pending_entry:
        raise HlmHedgeValidationError("no pending entry")
    pe = bundle.pending_entry
    px = Decimal(str(pe["assumed_fill_price"]))
    qty = Decimal(str(pe["qty"]))
    bundle.pending_entry = None
    return ingest_manual_sim_fill(
        bundle=bundle,
        hedge_action="main_long_open",
        fill_price=px,
        qty=qty,
        partial=False,
        drawing_id=None,
        line_price=px,
    )


def cancel_pending_entry(bundle: SimLabBundle) -> None:
    bundle.pending_entry = None
    save_bundle(bundle)


def build_lab_status(bundle: SimLabBundle | None) -> dict[str, Any]:
    if bundle is None:
        return {"simulation_lab_active": False}
    acct = bundle.accounting
    snap = _snapshot_from_accounting(bundle, acct)
    from .hlm_combined_be_v1 import compute_combined_be

    be = compute_combined_be(acct, snap, calculated_at=_utc())
    return {
        "simulation_lab_active": manual_lab_engaged(bundle),
        "simulation_mode": SIM_MODE,
        "data_source": DATA_SOURCE,
        "sim_setup_id": bundle.sim_setup_id,
        "order_execution_disabled": True,
        "mark_price": format(bundle.mark_price, "f") if bundle.mark_price else None,
        "pending_entry": bundle.pending_entry,
        "fill_count": len(bundle.fills),
        "history": list(bundle.history),
        "order_intent_log": list(bundle.order_intent_log),
        "accounting": acct.to_dict(),
        "combined_be": be.to_dict(),
        "not_live_filled": True,
    }