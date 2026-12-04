# HLM P1HFL-C — REAL Hedge Open Failure Root Cause (Verified)

**Status:** `HLM_P1HFLC_REAL_HEDGE_OPEN_FAILURE_ROOT_CAUSE_VERIFIED`  
**Date:** 2026-12-04 (UTC)  
**Production PID at incident:** 2542172  
**P1HFL-B:** not deployed at time of incident  

## Incident summary

REAL long limit placed and filled (400 DOGE @ 0.05589 avg, gen **g17**). Initial hedge stop market 50% did **not** appear on Bybit.

## Root causes (proven)

### A — Priority WS fill skipped hedge worker tick

After WS-first pending promotion, `skip_heavy_lifecycle=true` in `hlm_autonomous_worker_v1.py` prevented `process_real_worker_tick` (and thus `process_p1hfg_tick`) despite audit `hedge_would_run: true` and `promoted: true` (no `worker_tick_done` mark).

### B — Position response list vs dict crash

`process_p1hfg_tick` assumed `rec["positions"]` was a dict with `.get("long")`. When OM lacks `fetch_positions_direct`, `reconcile_positions` returns a CCXT **list** → `AttributeError` at `hlm_hedge_execution_v1.py:140` on periodic worker ticks (~every 15s).

## Not the cause

Exchange reject (D), sent-but-unconfirmed (E), or triggered hedge (F) — no hedge submit events in audit JSONL.

## Fix target

P1HFL-D — dispatch hedge on priority promotion; normalize positions; E2E regression; monitor JSONL path.