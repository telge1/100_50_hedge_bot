# tg20 Combined BE vs tradeable BE — one-tick investigation

**Scope:** read-only; no formula changes.

## Canonical pipeline (both replays)

1. `compute_combined_be` → mathematical BE (`hlm_combined_be_v1`)
2. `dl007_be_tick_exit_prices` → `tradeable_shared_be_price` → `round_trade_price` (`hlm_exit_orders_v1`, `hlm_instrument_precision_v1`)
3. DL-007: long TP = tradeable + 1 tick; short SL = tradeable − 1 tick (`hlm_exit_decisions_v1`)

Direction: LONG-primary; DOGEUSDT tick **0.00001**.

## Observed discrepancy

| Replay | Mathematical BE | `round_trade_price` | Tradeable (DL-007 center) |
|--------|-----------------|---------------------|---------------------------|
| Earlier reference | **0.04778156** | 0.04778 | **0.04779** (with full accounting stub + fees) |
| Latest tg20 test seed | **0.04778165** | 0.04778 | **0.04778** (nudge not applied) |

`round_trade_price` maps **both** 0.04778156 and 0.04778165 → **0.04778**.

## Root cause

1. **Mathematical BE delta (9e-8):** partial-TP replay fee seeding. Zero-fee entry/hedge yields **0.04772916**; split fees (0.009834 per leg) or hedge-only **0.019668** yield **0.04778165**. The historic **0.04778156** figure is a different fee/realized-PnL composition at partial TP, not a different BE formula.

2. **Tradeable ±1 tick:** `tradeable_shared_be_price` returns `rounded` when `accounting_status != "ok"` or net at rounded BE ≥ 0; otherwise **`rounded + tick`** (`hlm_exit_orders_v1` lines 59–95). With fee-inclusive ledger and `status_stub` containing `accounting: state.to_dict()` with `accounting_status: ok`, equal-exit net at **0.04778** can be slightly negative → tradeable **0.04779**. Latest test asserted `center_be_tradeable == "0.04778"` using the same function but the nudge boundary depends on **fees_paid**, **realized_gross_pnl** from partial close, and stub contents.

## Canonical expected (fee-inclusive tg20 partial, full accounting stub)

- Mathematical BE: **0.04778165** (±1e-8 vs prod snapshot)
- Tick-rounded BE: **0.04778**
- Tradeable BE: **0.04779** when nudge applies; **0.04778** when nudge does not
- DL-007 long TP / short SL: **0.04780** / **0.04778** when tradeable is **0.04779**

Evidence: offline script in delivery commit message / agent run on `replay(fee_mode='split'|'hedge_only')`.