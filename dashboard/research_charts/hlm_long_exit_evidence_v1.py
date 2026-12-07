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


def _recompute_summary(entry: dict[str, Any], *, trade_generation: int | str | None) -> dict[str, Any]:
    fills = list(entry.get("fills") or [])
    entry_qty_total = Decimal("0")
    exit_qty_total = Decimal("0")
    max_long_before = Decimal("0")
    sources: set[str] = set()
    exec_ids: list[str] = []
    latest_obs = 0.0
    latest_recv = 0.0
    stored_ref = _dec(entry.get("reference_long_qty_override"))

    for f in fills:
        kind = str(f.get("kind") or "exit")
        qty = _dec(f.get("exit_qty") if kind == "exit" else f.get("entry_qty")) or Decimal("0")
        if kind == "entry":
            entry_qty_total += qty
        else:
            exit_qty_total += qty
            lb = _dec(f.get("long_qty_before"))
            if lb is not None and lb > max_long_before:
                max_long_before = lb
        sources.add(str(f.get("source") or ""))
        eid = str(f.get("exec_id") or "")
        if eid and eid not in exec_ids:
            exec_ids.append(eid)
        latest_obs = max(latest_obs, float(f.get("observation_timestamp") or 0))
        latest_recv = max(latest_recv, float(f.get("received_timestamp") or 0))

    reference = stored_ref or max(entry_qty_total, max_long_before)
    full_exit = reference > 0 and exit_qty_total >= reference
    sym = str(entry.get("symbol") or "")
    sid = str(entry.get("live_setup_id") or "")
    summary = {
        "symbol": sym.upper(),
        "live_setup_id": sid,
        "trade_generation": trade_generation,
        "sources": sorted(s for s in sources if s),
        "entry_qty_total": format(entry_qty_total, "f"),
        "exit_qty_total": format(exit_qty_total, "f"),
        "reference_long_qty": format(reference, "f"),
        "full_exit_confirmed": full_exit,
        "exec_ids": exec_ids,
        "fill_count": len(fills),
        "latest_observation_timestamp": latest_obs or time.time(),
        "latest_received_timestamp": latest_recv or time.time(),
    }
    entry["summary"] = summary
    return summary


def _append_fill(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    fill: dict[str, Any],
) -> dict[str, Any]:
    key = _key(symbol=symbol, live_setup_id=live_setup_id, trade_generation=trade_generation)
    entry = _EXIT_STORE.get(key) or {
        "fills": [],
        "seen_exec_ids": set(),
        "symbol": symbol.upper(),
        "live_setup_id": live_setup_id,
    }
    seen = set(entry.get("seen_exec_ids") or set())
    exec_id = str(fill.get("exec_id") or "")
    if exec_id and exec_id in seen:
        return dict(entry.get("summary") or {})
    if exec_id:
        seen.add(exec_id)
    fills = list(entry.get("fills") or [])
    fills.append(fill)
    entry["fills"] = fills
    entry["seen_exec_ids"] = seen
    _EXIT_STORE[key] = entry
    return _recompute_summary(entry, trade_generation=trade_generation)


def record_ws_long_entry_fill(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    exec_id: str,
    entry_qty: Decimal,
    observation_timestamp: float | None = None,
    received_timestamp: float | None = None,
) -> dict[str, Any]:
    """Buy positionIdx=1 entry fill (supports partial entry accumulation)."""
    recv = float(received_timestamp or time.time())
    obs = float(observation_timestamp or recv)
    return _append_fill(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        fill={
            "kind": "entry",
            "source": "ws_execution",
            "exec_id": exec_id,
            "entry_qty": format(entry_qty, "f"),
            "observation_timestamp": obs,
            "received_timestamp": recv,
            "position_idx": 1,
            "side": "Buy",
        },
    )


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
    recv = float(received_timestamp or time.time())
    obs = float(observation_timestamp or recv)
    return _append_fill(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        fill={
            "kind": "exit",
            "source": "ws_execution",
            "exec_id": exec_id,
            "exit_qty": format(exit_qty, "f"),
            "long_qty_before": format(long_qty_before, "f"),
            "observation_timestamp": obs,
            "received_timestamp": recv,
            "position_idx": 1,
            "side": "Sell",
        },
    )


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
    order_id: str | None = None,
    order_link_id: str | None = None,
) -> dict[str, Any]:
    recv = float(received_timestamp or time.time())
    obs = float(observation_timestamp or recv)
    key = _key(symbol=symbol, live_setup_id=live_setup_id, trade_generation=trade_generation)
    entry = _EXIT_STORE.get(key) or {
        "fills": [],
        "seen_exec_ids": set(),
        "symbol": symbol.upper(),
        "live_setup_id": live_setup_id,
    }
    ref = _dec(reference_long_qty)
    if ref and ref > 0:
        entry["reference_long_qty_override"] = format(ref, "f")
    fill = {
        "kind": "exit",
        "source": "rest_history",
        "exec_id": exec_id,
        "exit_qty": format(exit_qty, "f"),
        "long_qty_before": format(reference_long_qty, "f"),
        "observation_timestamp": obs,
        "received_timestamp": recv,
        "position_idx": 1,
        "side": "Sell",
    }
    if order_id:
        fill["order_id"] = order_id
    if order_link_id:
        fill["order_link_id"] = order_link_id
    _EXIT_STORE[key] = entry
    return _append_fill(
        symbol=symbol,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        fill=fill,
    )


def ingest_rest_execution_rows(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    rows: list[dict[str, Any]],
    reference_long_qty: Decimal | None = None,
) -> dict[str, Any] | None:
    if reference_long_qty is not None and reference_long_qty > 0:
        key = _key(symbol=symbol, live_setup_id=live_setup_id, trade_generation=trade_generation)
        entry = _EXIT_STORE.get(key) or {
            "fills": [],
            "seen_exec_ids": set(),
            "symbol": symbol.upper(),
            "live_setup_id": live_setup_id,
        }
        entry["reference_long_qty_override"] = format(reference_long_qty, "f")
        _EXIT_STORE[key] = entry
    summary: dict[str, Any] | None = None
    for row in rows:
        summary = record_rest_long_exit_recovery(
            symbol=symbol,
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            exec_id=str(row.get("exec_id") or ""),
            exit_qty=_dec(row.get("exit_qty")) or Decimal("0"),
            reference_long_qty=_dec(row.get("reference_long_qty")) or Decimal("0"),
            observation_timestamp=row.get("observation_timestamp"),
            received_timestamp=row.get("received_timestamp"),
            order_id=str(row.get("order_id") or "") or None,
            order_link_id=str(row.get("order_link_id") or "") or None,
        )
    return summary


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
    session_doc: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if executor is None:
        return None
    fn = getattr(executor, "recover_long_exit_evidence_for_hlm", None)
    if not callable(fn):
        return None
    try:
        raw = fn(
            symbol=symbol.upper(),
            live_setup_id=live_setup_id,
            trade_generation=trade_generation,
            session_doc=session_doc,
        )
    except TypeError:
        try:
            raw = fn(symbol=symbol.upper(), live_setup_id=live_setup_id, trade_generation=trade_generation)
        except Exception:
            return None
    except Exception:
        return None
    if not isinstance(raw, dict) or not raw.get("ok"):
        return None
    if raw.get("recovery") and isinstance(raw["recovery"], dict) and raw["recovery"].get("full_exit_confirmed"):
        return dict(raw["recovery"])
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