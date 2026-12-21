# HLM V2 TG40-C — shared BE center for automatic LONG TP / SHORT SL

- **Baseline:** `96323dc2d6f2a3ee57d0f47dbef095beecc3cc6f` (TG40-A/B)
- **Mode:** CONTROLLED / ISOLATED DEV ONLY

## Change

`dl007_be_tick_exit_prices` in `hlm_exit_decisions_v1.py` sets both automatic default triggers to the same `tradeable_shared_be_price` center (removed ±1 tick offsets).

## Preserved

Combined BE math, `tradeable_shared_be_price` rounding and economic nudge, tick validation, DL-006, manual overrides via E4 `_target`, TG40-A/B lifecycle.

## Rollback

`recovery-pre-hlm-v2-tg40-c-shared-be-trigger-20261221T1930Z` → `96323dc2`