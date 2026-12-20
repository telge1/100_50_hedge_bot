# HLM V2 TG24-A — planned Partial TP / Re-Hedge overlay visibility (DEV VERIFIED)

**Date:** 2026-12-20  
**Branch:** `hlm-v2`  
**Baseline:** `7a38eee1f15451285ce7c515877cb85dfcaad6c7`  
**Scope:** Chart overlay composition only (no execution, ITLP persistence, hedge qty, or strategy).

## Root cause

`append_real_partial_tp_overlay` / `append_real_rehedge_overlay` treated “no REAL overlay row” plus inactive order display as terminal and called `strip_terminal_hedge_action_overlays`, removing planned SIM lines after LONG fill although preview strategy remained editable.

## Correction

When no REAL row is built, retire planned overlays only when `partial_tp_preview_strategy_editable` / `rehedge_preview_strategy_editable` is false (confirmed terminal or exchange-bound phase). Planned targets remain visible and editable until submission; REAL row path unchanged (SIM strip on REAL bind).

## Fixtures

- Session: `dashboard/research_charts/user_data/hlm_live_real_exec_v1/backups/pre_flat_position_reconcile_DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json.20261220T091704Z` (tg24)
- Preview: `dashboard/research_charts/user_data/hlm_live_preview_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json`

## Production

No production deployment in this assignment.