# HLM Modular V2 — Phase 1b.6 Entry calculator

**Status:** Development verified (not personally REAL verified)  
**Pre-change base:** `3da64da1` (Close Rest `e80bbe7a`)  
**Pre-tag:** `recovery-pre-hlm-modular-v2-phase1b6-entry-20261213T230000Z`  
**Phase 1b.6 commit:** _(after commit)_

## Extracted (baseline `599d08ef`)

- Entry qty: `round_qty(planned_q0)`; Variant-B adopt/block for main long/short open.
- Limit price tick rounding for entry prepare.
- Strategy validation: symbol, planned_long_qty, limit for Limit type.

## Regression

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **87 passed** |
| `test_hlm_prepare_entry_qty_sync_v1.py` | **PASS** |
| `test_hlm_verified_hedge_create_path_restored_v1.py` | **PASS** |
| `test_prepare_main_long_open_link_short` | **PASS** |
| P5 same-tick (isolated) | **PASS** |
| `test_hlm_p1hc_entry_only_preparation_v1.py` | **FAIL** `ready_for_start` — **same on pre-1b.6 HEAD** (not introduced) |

## Architecture

| Metric | Before (1b.5) | After (1b.6) |
|--------|---------------|--------------|
| `src/hlm` `.py` modules | 41 | 44 |