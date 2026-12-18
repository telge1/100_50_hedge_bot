"""Local simulation position provider for HLM dev (no network, no credentials)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_position_model_v1 import (
    BIAS_LONG,
    DATA_SOURCE_SIMULATION,
    HlmPositionLeg,
    HlmPositionSnapshot,
    SNAPSHOT_ACTIVE,
    SNAPSHOT_INACTIVE,
    SNAPSHOT_MISSING,
    SNAPSHOT_STALE,
    _IDX_LONG,
    _IDX_SHORT,
    _SIDE_LONG,
    _SIDE_SHORT,
    compute_hedge_ratio_pct,
    compute_unrealised_long_pnl,
    compute_unrealised_short_pnl,
    utc_now_iso,
)

_D = Decimal

# Symbol → scenario id for runtime (dev UI demos).
_SYMBOL_SCENARIO: dict[str, str] = {
    "DOGEUSDT": "A",
    "BNBUSDT": "B",
    "XRPUSDT": "C",
    "ETHUSDT": "D",
    "BTCUSDT": "E",
    "LINKUSDT": "F",
    "SOLUSDT": "G",
}


def _leg(
    symbol: str,
    *,
    side: str,
    position_idx: int,
    size: str,
    avg: str,
    mark: Decimal,
    updated_ms: int | None = None,
) -> HlmPositionLeg:
    sz = _D(size)
    ap = _D(avg)
    if side == _SIDE_LONG:
        upnl = compute_unrealised_long_pnl(size=sz, avg_price=ap, mark_price=mark)
    else:
        upnl = compute_unrealised_short_pnl(size=sz, avg_price=ap, mark_price=mark)
    return HlmPositionLeg(
        symbol=symbol,
        side=side,
        position_idx=position_idx,
        size=sz,
        avg_price=ap,
        unrealised_pnl=upnl,
        position_value=(sz * mark).quantize(Decimal("0.000001")),
        take_profit=None,
        stop_loss=None,
        updated_time=updated_ms,
    )


def _scenario_fixtures() -> dict[str, dict[str, Any]]:
    now = datetime.now(timezone.utc)
    stale_ts = (now - timedelta(hours=6)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    fresh_ms = int(now.timestamp() * 1000)

    doge_mark = _D("0.057000")
    doge_orig = _D("10000")

    def _doge_long_short(short_qty: str) -> dict[str, Any]:
        sym = "DOGEUSDT"
        short_sz = _D(short_qty)
        long_leg = _leg(sym, side=_SIDE_LONG, position_idx=_IDX_LONG, size="10000", avg="0.060000", mark=doge_mark, updated_ms=fresh_ms)
        short_leg = (
            _leg(sym, side=_SIDE_SHORT, position_idx=_IDX_SHORT, size=short_qty, avg="0.058000", mark=doge_mark, updated_ms=fresh_ms)
            if short_sz > 0
            else None
        )
        ratio = compute_hedge_ratio_pct(short_size=short_sz, original_main_qty=doge_orig)
        gross = (long_leg.unrealised_pnl or _D(0)) + ((short_leg.unrealised_pnl or _D(0)) if short_leg else _D(0))
        return {
            "symbol": sym,
            "bias": BIAS_LONG,
            "mark_price": doge_mark,
            "original_main_position_qty": doge_orig,
            "long_position": long_leg,
            "short_position": short_leg,
            "snapshot_status": SNAPSHOT_ACTIVE,
            "snapshot_timestamp": utc_now_iso(),
            "hedge_ratio_pct": ratio,
            "gross_unrealised_pnl": gross,
            "realized_pnl_included": None,
        }

    sol_mark = _D("142.500")
    sol_orig = _D("50")
    sol_long = _leg("SOLUSDT", side=_SIDE_LONG, position_idx=_IDX_LONG, size="50", avg="148.000", mark=sol_mark, updated_ms=fresh_ms)
    sol_short = _leg("SOLUSDT", side=_SIDE_SHORT, position_idx=_IDX_SHORT, size="20", avg="145.000", mark=sol_mark, updated_ms=fresh_ms)
    sol_ratio = compute_hedge_ratio_pct(short_size=_D("20"), original_main_qty=sol_orig)
    sol_gross = (sol_long.unrealised_pnl or _D(0)) + (sol_short.unrealised_pnl or _D(0))

    return {
        "A": _doge_long_short("5000"),
        "B": {**_doge_long_short("2500"), "symbol": "BNBUSDT"},
        "C": {
            **_doge_long_short("0"),
            "symbol": "XRPUSDT",
            "short_position": None,
            "hedge_ratio_pct": compute_hedge_ratio_pct(short_size=_D(0), original_main_qty=doge_orig),
            "gross_unrealised_pnl": _doge_long_short("0")["long_position"].unrealised_pnl,
        },
        "D": {
            "symbol": "ETHUSDT",
            "bias": BIAS_LONG,
            "mark_price": _D("3200.0"),
            "original_main_position_qty": None,
            "long_position": None,
            "short_position": None,
            "snapshot_status": SNAPSHOT_INACTIVE,
            "snapshot_timestamp": utc_now_iso(),
            "hedge_ratio_pct": None,
            "gross_unrealised_pnl": None,
            "realized_pnl_included": None,
        },
        "E": {
            "symbol": "BTCUSDT",
            "bias": BIAS_LONG,
            "mark_price": None,
            "original_main_position_qty": None,
            "long_position": None,
            "short_position": None,
            "snapshot_status": SNAPSHOT_MISSING,
            "snapshot_timestamp": utc_now_iso(),
            "hedge_ratio_pct": None,
            "gross_unrealised_pnl": None,
            "realized_pnl_included": None,
        },
        "F": {
            "symbol": "LINKUSDT",
            "bias": BIAS_LONG,
            "mark_price": _D("14.250"),
            "original_main_position_qty": _D("800"),
            "long_position": _leg(
                "LINKUSDT",
                side=_SIDE_LONG,
                position_idx=_IDX_LONG,
                size="800",
                avg="14.500",
                mark=_D("14.250"),
                updated_ms=fresh_ms - 3600_000,
            ),
            "short_position": _leg(
                "LINKUSDT",
                side=_SIDE_SHORT,
                position_idx=_IDX_SHORT,
                size="400",
                avg="14.100",
                mark=_D("14.250"),
                updated_ms=fresh_ms - 3600_000,
            ),
            "snapshot_status": SNAPSHOT_STALE,
            "snapshot_timestamp": stale_ts,
            "hedge_ratio_pct": compute_hedge_ratio_pct(short_size=_D("400"), original_main_qty=_D("800")),
            "gross_unrealised_pnl": None,
            "realized_pnl_included": None,
        },
        "G": {
            "symbol": "SOLUSDT",
            "bias": BIAS_LONG,
            "mark_price": sol_mark,
            "original_main_position_qty": sol_orig,
            "long_position": sol_long,
            "short_position": sol_short,
            "snapshot_status": SNAPSHOT_ACTIVE,
            "snapshot_timestamp": utc_now_iso(),
            "hedge_ratio_pct": sol_ratio,
            "gross_unrealised_pnl": sol_gross,
            "realized_pnl_included": None,
        },
    }


def scenario_ids() -> frozenset[str]:
    return frozenset(_scenario_fixtures().keys())


def build_snapshot_for_scenario(scenario_id: str, *, hedge_setup_id: str | None) -> HlmPositionSnapshot | None:
    spec = _scenario_fixtures().get(scenario_id.upper())
    if not spec:
        return None
    sym = str(spec["symbol"])
    return HlmPositionSnapshot(
        hedge_setup_id=hedge_setup_id,
        symbol=sym,
        data_source=DATA_SOURCE_SIMULATION,
        bias=str(spec.get("bias") or BIAS_LONG),
        snapshot_timestamp=str(spec["snapshot_timestamp"]),
        long_position=spec.get("long_position"),
        short_position=spec.get("short_position"),
        mark_price=spec.get("mark_price"),
        original_main_position_qty=spec.get("original_main_position_qty"),
        snapshot_status=str(spec["snapshot_status"]),
        hedge_ratio_pct=spec.get("hedge_ratio_pct"),
        gross_unrealised_pnl=spec.get("gross_unrealised_pnl"),
        realized_pnl_included=spec.get("realized_pnl_included"),
    )


def _relabel_leg(leg: HlmPositionLeg | None, symbol: str) -> HlmPositionLeg | None:
    if leg is None:
        return None
    return HlmPositionLeg(
        symbol=symbol,
        side=leg.side,
        position_idx=leg.position_idx,
        size=leg.size,
        avg_price=leg.avg_price,
        unrealised_pnl=leg.unrealised_pnl,
        position_value=leg.position_value,
        take_profit=leg.take_profit,
        stop_loss=leg.stop_loss,
        updated_time=leg.updated_time,
    )


def _finalize_snapshot(base: HlmPositionSnapshot, *, symbol: str, hedge_setup_id: str | None) -> HlmPositionSnapshot:
    sym = symbol.upper()
    long_l = _relabel_leg(base.long_position, sym)
    short_l = _relabel_leg(base.short_position, sym)
    gross = base.gross_unrealised_pnl
    if gross is None and (long_l or short_l):
        gross = (long_l.unrealised_pnl or _D(0)) + ((short_l.unrealised_pnl or _D(0)) if short_l else _D(0))
    return HlmPositionSnapshot(
        hedge_setup_id=hedge_setup_id,
        symbol=sym,
        data_source=base.data_source,
        bias=base.bias,
        snapshot_timestamp=base.snapshot_timestamp,
        long_position=long_l,
        short_position=short_l,
        mark_price=base.mark_price,
        original_main_position_qty=base.original_main_position_qty,
        snapshot_status=base.snapshot_status,
        hedge_ratio_pct=base.hedge_ratio_pct,
        gross_unrealised_pnl=gross,
        realized_pnl_included=base.realized_pnl_included,
    )


def resolve_simulation_snapshot(*, symbol: str, hedge_setup_id: str | None) -> HlmPositionSnapshot | None:
    if not hlm_dev.sim_mode_enabled():
        return None
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    from .hlm_manual_sim_lab_v1 import load_bundle, manual_sim_reset_pending, _snapshot_from_accounting
    from .hlm_manual_sim_status_v1 import blocks_dev_scenario, manual_lab_ssot

    if manual_sim_reset_pending(symbol=sym, hedge_setup_id=hedge_setup_id):
        return HlmPositionSnapshot(
            hedge_setup_id=hedge_setup_id,
            symbol=sym,
            data_source=DATA_SOURCE_SIMULATION,
            bias=BIAS_LONG,
            snapshot_timestamp=utc_now_iso(),
            long_position=None,
            short_position=None,
            mark_price=None,
            original_main_position_qty=None,
            snapshot_status=SNAPSHOT_INACTIVE,
            hedge_ratio_pct=None,
            gross_unrealised_pnl=None,
            realized_pnl_included=None,
        )

    bundle = load_bundle(symbol=sym, hedge_setup_id=hedge_setup_id)
    if bundle is not None and manual_lab_ssot(bundle) and bundle.pending_entry and not bundle.fills:
        return HlmPositionSnapshot(
            hedge_setup_id=bundle.sim_setup_id,
            symbol=sym,
            data_source=DATA_SOURCE_SIMULATION,
            bias=BIAS_LONG,
            snapshot_timestamp=utc_now_iso(),
            long_position=None,
            short_position=None,
            mark_price=Decimal(str(bundle.pending_entry["assumed_fill_price"])),
            original_main_position_qty=None,
            snapshot_status=SNAPSHOT_INACTIVE,
            hedge_ratio_pct=None,
            gross_unrealised_pnl=None,
            realized_pnl_included=None,
        )
    if bundle is not None and bundle.fills:
        acct = bundle.accounting
        return _finalize_snapshot(
            _snapshot_from_accounting(bundle, acct), symbol=sym, hedge_setup_id=bundle.sim_setup_id
        )
    if bundle is not None and blocks_dev_scenario(bundle):
        return HlmPositionSnapshot(
            hedge_setup_id=bundle.sim_setup_id,
            symbol=sym,
            data_source=DATA_SOURCE_SIMULATION,
            bias=BIAS_LONG,
            snapshot_timestamp=utc_now_iso(),
            long_position=None,
            short_position=None,
            mark_price=None,
            original_main_position_qty=None,
            snapshot_status=SNAPSHOT_INACTIVE,
            hedge_ratio_pct=None,
            gross_unrealised_pnl=None,
            realized_pnl_included=None,
        )
    scenario = _SYMBOL_SCENARIO.get(sym)
    if not scenario:
        return HlmPositionSnapshot(
            hedge_setup_id=hedge_setup_id,
            symbol=sym,
            data_source=DATA_SOURCE_SIMULATION,
            bias=BIAS_LONG,
            snapshot_timestamp=utc_now_iso(),
            long_position=None,
            short_position=None,
            mark_price=None,
            original_main_position_qty=None,
            snapshot_status=SNAPSHOT_MISSING,
            hedge_ratio_pct=None,
            gross_unrealised_pnl=None,
            realized_pnl_included=None,
        )
    snap = build_snapshot_for_scenario(scenario, hedge_setup_id=hedge_setup_id)
    if not snap:
        return None
    return _finalize_snapshot(snap, symbol=sym, hedge_setup_id=hedge_setup_id)


def apply_snapshot_to_hlm_status(status: dict[str, Any], snapshot: HlmPositionSnapshot | None) -> dict[str, Any]:
    out = dict(status)
    if snapshot is None:
        out["position_snapshot"] = None
        out["data_source"] = None
        return out
    snap_d = snapshot.to_dict()
    out["position_snapshot"] = snap_d
    out["data_source"] = snapshot.data_source
    out["bias"] = snapshot.bias
    out["snapshot_status"] = snapshot.snapshot_status
    pos = dict(out.get("position") or {})
    long_l = snapshot.long_position
    short_l = snapshot.short_position
    pos["long_size"] = format(long_l.size, "f") if long_l else None
    pos["long_entry_avg"] = format(long_l.avg_price, "f") if long_l else None
    pos["short_size"] = format(short_l.size, "f") if short_l else None
    pos["short_entry_avg"] = format(short_l.avg_price, "f") if short_l else None
    pos["current_hedge_pct"] = (
        float(snapshot.hedge_ratio_pct) if snapshot.hedge_ratio_pct is not None else None
    )
    pos["original_main_qty"] = (
        format(snapshot.original_main_position_qty, "f")
        if snapshot.original_main_position_qty is not None
        else None
    )
    pos["mark_price"] = format(snapshot.mark_price, "f") if snapshot.mark_price is not None else None
    out["position"] = pos
    pnl = dict(out.get("pnl") or {})
    pnl["long_pnl"] = (
        format(long_l.unrealised_pnl, "f") if long_l and long_l.unrealised_pnl is not None else None
    )
    pnl["short_pnl"] = (
        format(short_l.unrealised_pnl, "f") if short_l and short_l.unrealised_pnl is not None else None
    )
    pnl["realized_hedge_pnl"] = (
        format(snapshot.realized_pnl_included, "f") if snapshot.realized_pnl_included is not None else None
    )
    pnl["total_net_pnl"] = (
        format(snapshot.gross_unrealised_pnl, "f") if snapshot.gross_unrealised_pnl is not None else None
    )
    pnl["break_even"] = None
    out["pnl"] = pnl
    out["simulation"] = True
    out["order_execution_disabled"] = True
    return out