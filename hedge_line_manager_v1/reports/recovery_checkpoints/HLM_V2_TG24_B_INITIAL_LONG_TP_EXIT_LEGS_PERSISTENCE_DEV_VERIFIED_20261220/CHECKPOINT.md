# HLM V2 TG24-B — initial LONG TP exit_legs persistence (DEV VERIFIED)

**Date:** 2026-12-20  
**Branch:** `hlm-v2`  
**Baseline:** `1727381a7000508f9426138bdda40bb406362a9e` (TG24-A preserved)  
**Scope:** Initial LONG TP worker path only — in-memory `sess_doc` aligned with merged `exit_legs`.

## Root cause

After `merge_worker_exit_legs`, confirmed `long_tp` was scoped-persisted but `sess_doc["exit_legs"]` remained `{}`. Later `persist_real_session_patch(..., sess_doc)` in the same tick (e.g. full-trade closure) overwrote disk with empty legs while `applied_exit_revision` remained set.

## Correction

Assign `sess_doc["exit_legs"] = legs_init` immediately after merge on the initial LONG TP worker path, before scoped persist and any subsequent full-session patch in the tick.

## Production reference

TG24 `trade_generation` **24**, audit `trading_stop_sync` 2026-12-20T09:15:38Z, backup `pre_flat_position_reconcile_...20261220T091704Z` with `exit_legs: {}` and matching `applied_exit_revision`.

## Production deployment

Not authorized in this assignment.