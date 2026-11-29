"""Phase 6N — V2 backtest (nearest lower TP gate) on LMV2 SSOT + floor guard."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

from research_charts.historical_lmv2_frozen_short_backtest_v1 import (
    DEFAULT_TEST_NOTIONAL_USDT,
    ExecutionModel,
    PANE_FROM_DEFAULT,
    RawShortSignal,
    SignalFunnel,
    TradeRecord,
    apply_single_position_policy,
    simulate_short_trade,
    summarize_trades,
    trades_to_csv,
)
from research_charts.historical_lmv2_frozen_short_paths_v1 import load_frozen_entry_module, verify_frozen_entry_hash
from research_charts.historical_lmv2_frozen_short_signal_v1 import _utc, load_market_and_bars, parse_decision_close
from research_charts.historical_lmv2_frozen_short_signal_v2_nearest_lower import evaluate_decision_v2
from research_charts.historical_lmv2_nearest_lower_tp_v2 import REJECT_MIN_TP_NEAREST_LOWER, STRATEGY_VARIANT
from research_charts.historical_lmv2.strategy_loop import four_h_closes_from_market
from research_charts.historical_lmv2_ssot_floor_guard_v1 import SsotH4FloorGuard
from research_charts.historical_pool_state_v1 import HistoricalPoolStateError


@dataclass
class SignalFunnelV2(SignalFunnel):
    nearest_lower_min_tp_blocked: int = 0
    no_valid_lower_blocked: int = 0


def walk_raw_signals_v2(
    *,
    symbol: str,
    bars15: list[dict],
    market: dict,
    pool_detail: int,
    replay_from: datetime,
    report_from: datetime,
    report_to: datetime,
    client=None,
    database: str | None = None,
) -> tuple[list[RawShortSignal], SignalFunnelV2]:
    guard = SsotH4FloorGuard(
        symbol,
        replay_from,
        report_to + timedelta(days=2),
        pool_detail_4h=10,
        four_h_bar_closes=four_h_closes_from_market(market),
        client=client,
        database=database,
    )
    seen: set[str] = set()
    fn = SignalFunnelV2()
    out: list[RawShortSignal] = []

    for bar in bars15:
        moment = _utc(bar["close_time"])
        if moment < replay_from:
            guard.advance(bar, moment)
            continue
        fn.bars_replayed += 1
        blocked, _reason = guard.advance(bar, moment)
        if moment < report_from or moment > report_to:
            continue
        fn.decisions_in_window += 1
        try:
            tr = evaluate_decision_v2(
                symbol=symbol,
                bar=bar,
                market=market,
                pool_detail=pool_detail,
                client=client,
                database=database,
                seen_pool_ids=seen,
            )
        except HistoricalPoolStateError:
            fn.ch_publication_missing += 1
            continue

        td = tr.to_dict()
        if not tr.entry_setup:
            continue
        fn.entry_setup_candidates += 1
        if tr.block_reason == "DOWN_4H_FALSE":
            fn.down_4h_blocked += 1
            continue
        if tr.block_reason == REJECT_MIN_TP_NEAREST_LOWER:
            fn.nearest_lower_min_tp_blocked += 1
            continue
        if tr.block_reason == "NO_VALID_LOWER":
            fn.no_valid_lower_blocked += 1
            continue
        if blocked:
            fn.floor_guard_blocked += 1
            continue
        if tr.block_reason == "EPISODE_ALREADY_SEEN":
            fn.duplicate_pool_skipped += 1
            continue
        if not tr.signal:
            continue
        seen.add(str(tr.entry_pool_id))
        fn.raw_signals += 1
        out.append(
            RawShortSignal(
                decision_close=tr.decision_close,
                entry_open=tr.candle_open_utc,
                entry_pool_id=str(tr.entry_pool_id),
                stop_price=float(tr.stop_price),
                tp_top=float(tr.tp_top),
                tp_pool_id=(tr.extra or {}).get("tp_pool_id"),
                gap_pct=tr.gap_pct,
                down_4h=bool(tr.down_4h),
                floor_guard_blocked=False,
                trace=td,
            )
        )
    return out, fn


def run_backtest_window_v2(
    *,
    symbol: str = "DOGEUSDT",
    report_first_decision_close: str,
    report_last_decision_close: str,
    pool_detail: int = 10,
    pane_from: datetime | None = None,
    client=None,
    database: str | None = None,
    notional_usdt: float = DEFAULT_TEST_NOTIONAL_USDT,
) -> dict:
    from research_charts.historical_lmv2_frozen_short_backtest_v1 import HORIZON_BARS

    verify = verify_frozen_entry_hash()
    if not verify["match"]:
        return {"verdict": "STOP", "reason": "FROZEN_HASH_MISMATCH", "verify": verify}

    fe = load_frozen_entry_module()
    r0 = parse_decision_close(report_first_decision_close)
    r1 = parse_decision_close(report_last_decision_close)
    pane_from = pane_from or PANE_FROM_DEFAULT
    horizon_end = r1 + timedelta(minutes=15 * HORIZON_BARS)

    market, bars15, load_meta = load_market_and_bars(
        symbol,
        pane_from=pane_from,
        pane_to=horizon_end,
        client=client,
    )
    raw, funnel = walk_raw_signals_v2(
        symbol=symbol,
        bars15=bars15,
        market=market,
        pool_detail=pool_detail,
        replay_from=pane_from,
        report_from=r0,
        report_to=r1,
        client=client,
        database=database,
    )
    data_last_idx = len(bars15) - 1

    trades_nb: list[TradeRecord] = []
    for sig in raw:
        trades_nb.append(
            simulate_short_trade(
                sig, bars15, model=ExecutionModel.NEXT_BAR_OPEN, notional_usdt=notional_usdt, data_last_idx=data_last_idx
            )
        )

    trades_nb = apply_single_position_policy(trades_nb)
    funnel.position_suppressed = sum(1 for t in trades_nb if t.suppressed)

    return {
        "strategy_variant": STRATEGY_VARIANT,
        "verify": verify,
        "frozen_constants": {
            "MIN_GAP_PCT": fe.MIN_GAP_PCT,
            "MIN_TP_PCT": fe.MIN_TP_PCT,
            "STOP_PAD": fe.STOP_PAD,
            "HORIZON_BARS": HORIZON_BARS,
            "tp_rule": "nearest_lower_top_with_min_tp_entry_gate_v2",
        },
        "load_meta": load_meta,
        "funnel": funnel,
        "raw_signals": [asdict(s) for s in raw],
        "trades_next_bar_open": trades_nb,
        "notional_usdt": notional_usdt,
    }
