# HLM V2 — Canonical merge candidate (dev verified)

**Status:** `HLM_V2_CANONICAL_MERGE_CANDIDATE_DEV_VERIFIED`  
**Date:** 2026-12-18  
**Branch:** `hlm-v2`  
**Pre-merge baseline:** `139c6245` (tag `HLM_V2_PRE_COMBINED_WORKER_P3_MERGE_20261218`)  
**Feature tip merged:** `f03376e6`  
**Merge commit:** `84d177bc`  
**Deployment:** none

## Merge content

- Combined WS/REST worker bridge + P2/P3 market price independence (`24ff79fe`…`33837b73`).
- Flat lifecycle union in `flat_position_lifecycle.py`: orphan `close_rest_auto_v1` archive (`139c6245` / `dedf9550`) **and** owned-order cancel on `open_orders_remain` (P3 block from feature).
- Nine-step harness import alignment (`f03376e6`).

## Verification (independent, canonical root)

Env: `PYTHONPATH=src:$PWD/dashboard:$PWD`, mock guards, `POOLS_OB_DELTA_BOT_ROOT` set.

| Gate | Result |
|------|--------|
| 115-test bundle (`HLM_V2_MODULAR_FINAL_INTEGRATION_DEV_VERIFIED_20261218.md`) | **115 passed** |
| Nine-step `test_long_primary_complete_trading_chain_integration_v1.py` (flag OFF) ×5 | **5/5 PASS** |
| Nine-step with `HLM_V2_ISOLATED_PRIVATE_WS_WORKER=1` ×3 | **3/3 PASS** |
| Worker bridge with flag ON (`test_hlm_combined_worker_ws_rest_market_price_v1` + `test_hlm_v2_ws_rest_worker_bridge_v1`) | **5/5 PASS** |

No `HlmSessionRevisionStaleError` in nine-step runs on this candidate.

## Rollback

`git checkout HLM_V2_PRE_COMBINED_WORKER_P3_MERGE_20261218` (→ `139c6245`) on `hlm-v2` after operator authorization.

## Production

No systemd/env flag activation; `HLM_V2_ISOLATED_PRIVATE_WS_WORKER` remains OFF in production shape.