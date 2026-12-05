# COLS V1 Live Audit Monitor — ACTIVE

**Status:** `HLM_COLS_V1_MONITOR_ACTIVE`  
**Production code:** `5d9492da` (REAL drawing ownership lifecycle + preview/drag 400 fix)  
**MainPID:** `2756339` (since 2026-12-05T09:22Z deploy)  
**Cache buster:** `hlm-prepared-line-price-sync-v1`  
**Native amend:** `HLM_HEDGE_STOP_NATIVE_AMEND=1`

**Baseline log:** `monitor_post_real_drawing_ownership_20261205T0922Z.log`

**Recovered automatically:** `d-6b9d95c75afa` → `HLM_SIM` / `DRAFT`, no stale exchange binding (`hlm_live_real_state`).

Watch next prepared cycle: red/orange/green drag parity, `limit_price` **0.04591** on preview load, no HTTP 500 on validation-only preview drags.