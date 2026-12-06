# HLM — PREPARE LONG from empty setup — fixed

**Status:** `HLM_PREPARE_LONG_FROM_EMPTY_SETUP_FIXED`  
**Date:** 2026-12-06 (UTC)  
**Cache buster:** `hlm-prepare-long-empty-setup-v1`  
**Production deploy:** not executed (awaiting approval)

## Root cause

1. **Trade PREPARE LONG** called **`runCanonicalLiveSync`** (LIVE `prepare` + **`sync`**). Full **sync/validate** requires hedge action lines → fails on empty setup after reset. Errors surfaced only in `#hlmSyncStatus` / status bar → operator saw **no visible action** and **no green prepared overlay**.
2. **E2E / compact shell:** hidden `#hlmSimPrepareLong` without `#hlmSimFillEntry` made **`bindSimLab()` throw** during **`init()`**, so **`#hlmTradePrepareLong` click handlers never bound** (same class of “button does nothing” in stripped shells).

Manual SIM **Prepare Long** already used **`/api/research/hlm/sim/entry/prepare`** → `PREPARED_SIM`, `long_limit_prepared` overlay, **no hedge lines required**.

## Fix (minimal)

- Trade **PREPARE LONG** reuses **`simEntryPrepareRequest`** (same endpoint as SIM lab).
- After SIM prepare: **`afterSimLabMutation`** (chart overlays + panel) → optional **`live/preview/prepare`** only (strategy on disk, **no** full sync).
- Full hedge validation remains on **START REAL** / explicit sync when lines exist.
- **`#hlmTradePrepareLongErr`**: concrete success/error text directly under the button.
- Tick rounding (e.g. `0.048475` → `0.04847`) reflected in limit field + feedback.
- **`bindSimLab`**: guard optional SIM fill control (partial shell / compact E2E no longer breaks `init()`).

## Tests

| Asset | Result |
|-------|--------|
| `test_hlm_prepare_long_from_empty_setup_v1.py` | PASS |
| `test_hlm_prepare_long_empty_setup_browser_e2e` | `HLM_PREPARE_LONG_FROM_EMPTY_SETUP_BROWSER_VERIFIED` |
| `hlm_run_regression_bundle.sh` | **244 passed**, 12 deselected |

## Operator (post-deploy)

1. Hard refresh `hlm-prepare-long-empty-setup-v1`.
2. Empty DRAFT after reset → set Limit / Qty / Price → **PREPARE LONG**.
3. Expect green **LONG LIMIT PREPARED** line + success line under button.
4. Assign hedge lines → sync → START when valid.