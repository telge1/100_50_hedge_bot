# HLM V1 Close Rest deferred activation (2026-12-12)

**Pre-change tag:** `recovery-pre-hlm-close-rest-deferred-activation-20261212T1225Z` → `07565e3c`  
**Production:** disarmed MainPID **779586** — no deploy.

## Defect

`CLOSE_REST_TRIGGER_ALREADY_CROSSED` was in `TERMINAL_CLOSE_REST` and the submission terminal guard in `process_automatic_close_rest_v1`, so ticks returned `close_rest_already_handled` and never re-evaluated.

## Correction

- `CLOSE_REST_TRIGGER_ALREADY_CROSSED` is **deferred** only (removed from `TERMINAL_CLOSE_REST`).
- Crossed trigger: persist deferred state, return `close_rest_trigger_deferred` (no writes).
- Subsequent ticks re-run full prerequisites; when not crossed, clear deferred state and submit once.
- Abort deferred on hedge leg flat or `trade_generation` ≠ `confirmed_hedge_entry_trade_generation`.
- Close-rest qty uses `coordinator_exposure_qtys` (fresh Position Authority).

## tg20 verification

`test_hlm_tg20_close_rest_deferred_activation_v1.py` — trigger **0.04744**, defer at **0.04767**, submit once at **0.04743**, duplicate blocked after bind.

## BE rounding investigation (read-only)

See `BE_DL007_ROUNDING_INVESTIGATION.md`. Both replay paths use `dl007_be_tick_exit_prices` → `tradeable_shared_be_price` → `round_trade_price`. One-tick tradeable difference is the **fee-inclusive mathematical BE** plus optional **+1 tick nudge** when equal-exit net PnL at rounded BE is negative (`hlm_exit_orders_v1.tradeable_shared_be_price`).

## Tests

- `test_hlm_tg20_close_rest_deferred_activation_v1.py`
- `test_hlm_automatic_close_rest_v1.py::test_trigger_already_crossed_blocks` (updated)