"""V2 short signals: nearest lower TP + MIN_TP as entry gate (frozen V1 file untouched)."""

from __future__ import annotations

from typing import Any

from research_charts.historical_lmv2_backtester_input_bridge_v1 import load_historical_lmv2_backtester_input_at_close
from research_charts.historical_lmv2_frozen_short_paths_v1 import (
    _FREEZE_COMMIT,
    _FREEZE_TAG,
    load_frozen_entry_module,
)
from research_charts.historical_lmv2_frozen_short_signal_v1 import (
    DecisionTrace,
    _bar_dict_for_trace,
    _iso_z,
    _utc,
)
from research_charts.historical_lmv2_nearest_lower_tp_v2 import (
    REJECT_MIN_TP_NEAREST_LOWER,
    STRATEGY_VARIANT,
    entry_setup_nearest_lower_v2,
)
from research_charts.historical_lmv2_ssot_legacy_bridge_v1 import legacy_pools_from_bridge_state

SIGNAL_VERSION = "historical_lmv2_frozen_short_signal_v2_nearest_lower"


def evaluate_decision_v2(
    *,
    symbol: str,
    bar: dict,
    market: dict,
    pool_detail: int,
    client=None,
    database: str | None = None,
    seen_pool_ids: set[str] | None = None,
) -> DecisionTrace:
    fe = load_frozen_entry_module()
    moment = _utc(bar["close_time"])
    dc = moment
    open_time = _utc(bar["open_time"])
    db = database
    if db is None and client is not None:
        db = getattr(client, "database", None)

    bridge = load_historical_lmv2_backtester_input_at_close(
        dc,
        symbol=symbol,
        timeframe="15m",
        pool_detail=int(pool_detail),
        client=client,
        database=db,
    )
    pools = legacy_pools_from_bridge_state(bridge, decision_close=dc)
    pool_ids = [p["pool_id"] for p in pools]

    h4_index = fe.last_closed_index(market["4h"]["bars"], moment)
    down = False
    h4_ct: str | None = None
    if h4_index is not None:
        down = bool(fe.down_4h(market["4h"]["bars"], h4_index))
        h4_ct = _iso_z(market["4h"]["bars"][h4_index]["close_time"])

    setup, setup_block, v2_trace = entry_setup_nearest_lower_v2(pools, bar, moment, fe)
    upper_phase = bool(v2_trace.get("upper_phase"))
    block: str | None = setup_block
    signal = False
    entry_pool_id = None
    stop_price = None
    tp_top = None
    gap_val = None
    seen_skip = False

    if setup is None:
        if block is None:
            block = "NO_ENTRY_SETUP"
    elif not down:
        block = "DOWN_4H_FALSE"
    else:
        pool, upper, lower, gap = setup
        entry_pool_id = pool["pool_id"]
        stop_price = round(pool["top"] * (1.0 + fe.STOP_PAD), 8)
        tp_top = float(lower["top"])
        gap_val = round(gap, 4)
        if seen_pool_ids is not None and entry_pool_id in seen_pool_ids:
            seen_skip = True
            block = "EPISODE_ALREADY_SEEN"
        else:
            signal = True
            if seen_pool_ids is not None:
                seen_pool_ids.add(entry_pool_id)

    return DecisionTrace(
        decision_close=_iso_z(dc),
        candle_open_utc=_iso_z(open_time),
        pool_detail=int(pool_detail),
        bridge_input_state_hash=bridge.input_state_hash,
        snapshot_id=bridge.snapshot_id,
        active_member_count=bridge.active_member_count,
        pool_ids=pool_ids,
        bar=_bar_dict_for_trace(bar),
        down_4h=down if h4_index is not None else None,
        h4_close_time=h4_ct,
        entry_setup=upper_phase,
        block_reason=block,
        signal=signal,
        entry_pool_id=entry_pool_id,
        stop_price=stop_price,
        tp_top=tp_top,
        gap_pct=gap_val,
        seen_pool_would_skip=seen_skip,
        extra={
            "strategy_variant": STRATEGY_VARIANT,
            "signal_version": SIGNAL_VERSION,
            "next_upper_id": (setup[1]["pool_id"] if setup else None),
            "tp_pool_id": (setup[2]["pool_id"] if setup else None),
            "v2_nearest_lower": v2_trace,
            "freeze_tag": _FREEZE_TAG,
            "freeze_commit": _FREEZE_COMMIT,
        },
    )
