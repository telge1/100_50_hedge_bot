"""Long-exit evidence for opening-hedge cancel authorization (generation-scoped)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

_EXIT_STORE: dict[str, dict[str, Any]] = {}


def _key(*, symbol: str, live_setup_id: str, trade_generation: int | str | None) -> str:
    gen = trade_generation if trade_generation is not None else "0"
    return f"{symbol.upper()}:{live_setup_id}:{gen}"


def _dec(val: Any) -> Decimal | None:
    if val is None:
        return None
    try:
        d = Decimal(str(val))
    except Exception:
        return None
    if not d.is_finite():
        return None
    return d


def clear_long_exit_evidence_store() -> None:
    _EXIT_STORE.clear()


def record_ws_long_exit_fill(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    exec_id: str,
    exit_qty: Decimal,
    long_qty_before: Decimal,
    observation_timestamp: float | None = None,
    received_timestamp: float | None = None,
) -> dict[str, Any]:
    """Sell positionIdx=1 execution applied to accounting."""
    key = _key(symbol=symbol, live_setup_id=live_setup_id, trade_generation=trade_generation)
    recv = float(received_timestamp or time.time())
    obs = float(observation_timestamp or recv)
    entry = _EXIT_STORE.get(key) or {"fills": [], "seen_exec_ids": set()}
    seen = entry.get("seen_exec_ids") or set()
    if exec_id and exec_id in seen:
        return dict(entry.get("summary") or {})
    if exec_id:
        seen.add(exec_id)
    fills = list(entry.get("fills") or [])
    fills.append(
        {
            "source": "ws_execution",
            "exec_id": exec_id,
            "exit_qty": format(exit_qty, "f"),
            "long_qty_before": format(long_qty_before, "f"),
            "observation_timestamp": obs,
            "received_timestamp": recv,
            "position_idx": 1,
            "side": "Sell",
        }
    )
    total_exit = sum(_dec(f.get("exit_qty")) or Decimal("0") for f in fills)
    full_exit = long_qty_before > 0 and total_exit >= long_qty_before
    summary = {
        "symbol": symbol.upper(),
        "live_setup_id": live_setup_id,
        "trade_generation": trade_generation,
        "sources": ["ws_execution"],
        "exit_qty_total": format(total_exit, "f"),
        "reference_long_qty": format(long_qty_before, "f"),
        "full_exit_confirmed": full_exit,
        "latest_observation_timestamp": max(float(f["observation_timestamp"]) for f in fills),
        "latest_received_timestamp": recv,
    }
    _EXIT_STORE[key] = {"fills": fills, "seen_exec_ids": seen, "summary": summary}
    return dict(summary)


def record_rest_long_exit_recovery(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    exec_id: str,
    exit_qty: Decimal,
    reference_long_qty: Decimal,
    observation_timestamp: float | None = None,
    received_timestamp: float | None = None,
) -> dict[str, Any]:
    key = _key(symbol=symbol, live_setup_id=live_setup_id, trade_generation=trade_generation)
    recv = float(received_timestamp or time.time())
    obs = float(observation_timestamp or recv)
    entry = _EXIT_STORE.get(key) or {"fills": [], "seen_exec_ids": set()}
    seen = set(entry.get("seen_exec_ids") or set())
    if exec_id and exec_id in seen:
        return dict(entry.get("summary") or {})
    if exec_id:
        seen.add(exec_id)
    fills = list(entry.get("fills") or [])
    fills.append(
        {
            "source": "rest_history",
            "exec_id": exec_id,
            "exit_qty": format(exit_qty, "f"),
            "long_qty_before": format(reference_long_qty, "f"),
            "observation_timestamp": obs,
            "received_timestamp": recv,
            "position_idx": 1,
            "side": "Sell",
        }
    )
    total_exit = sum(_dec(f.get("exit_qty")) or Decimal("0") for f in fills)
    full_exit = reference_long_qty > 0 and total_exit >= reference_long_qty
    sources = sorted({str(f.get("source")) for f in fills})
    summary = {
        "symbol": symbol.upper(),
        "live_setup_id": live_setup_id,
        "trade_generation": trade_generation,
        "sources": sources,
        "exit_qty_total": format(total_exit, "f"),
        "reference_long_qty": format(reference_long_qty, "f"),
        "full_exit_confirmed": full_exit,
        "latest_observation_timestamp": max(float(f["observation_timestamp"]) for f in fills),
        "latest_received_timestamp": recv,
    }
    _EXIT_STORE[key] = {"fills": fills, "seen_exec_ids": seen, "summary": summary}
    return dict(summary)


def get_long_exit_evidence(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
) -> dict[str, Any] | None:
    key = _key(symbol=symbol, live_setup_id=live_setup_id, trade_generation=trade_generation)
    entry = _EXIT_STORE.get(key)
    if not entry:
        return None
    return dict(entry.get("summary") or {})


def attempt_rest_long_exit_recovery(
    executor: Any | None,
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
) -> dict[str, Any] | None:
    if executor is None:
        return None
    fn = getattr(executor, "recover_long_exit_evidence_for_hlm", None)
    if not callable(fn):
        return None
    try:
        raw = fn(symbol=symbol.upper(), live_setup_id=live_setup_id, trade_generation=trade_generation)
    except Exception:
        return None
    if not isinstance(raw, dict) or not raw.get("ok"):
        return None
    return record_rest_long_exit_recovery(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        exec_id=str(raw.get("exec_id") or raw.get("execution_id") or f"rest-{time.time()}"),
        exit_qty=_dec(raw.get("exit_qty")) or Decimal("0"),
        reference_long_qty=_dec(raw.get("reference_long_qty")) or Decimal("0"),
        observation_timestamp=raw.get("observation_timestamp"),
        received_timestamp=raw.get("received_timestamp"),
    )