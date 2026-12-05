# COLS V1 Live Audit Monitor — ACTIVE

**Status:** `HLM_COLS_V1_MONITOR_ACTIVE`  
**Production code:** `38ddf64d` (REAL hedge line routing + price sync + fill-priority amend abort)  
**MainPID:** `2726355` (since 2026-12-05 post-deploy)  
**Cache buster:** `hlm-real-hedge-line-routing-price-sync-fill-priority-v1`  
**Native amend:** `HLM_HEDGE_STOP_NATIVE_AMEND=1`

**Baseline log:** `monitor_post_real_hedge_line_routing_price_sync_20261205T0745Z.log`

Watch next REAL cycle for: fill→hedge latency, trigger parity, `hedge_open_real` drag amend, stable order id/qty.