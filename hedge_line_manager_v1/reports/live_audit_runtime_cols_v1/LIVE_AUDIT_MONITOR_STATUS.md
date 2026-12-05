# COLS V1 Live Audit Monitor — REAL execution verification armed

**Status:** `HLM_FAST_HEDGE_DISPATCH_IMMEDIATE_ORDER_BINDING_DEPLOYED_READY`  
**Frozen baseline tag:** `stable-hlm-trading-panel-realtime-browser-verified-20261205`  
**HEAD:** `abf2f238` (fast hedge dispatch + immediate REAL hedge bind refresh)  
**MainPID:** `2775728` (since 2026-12-05 deploy restart UTC ~10:20Z)  
**Cache buster (browser):** `hlm-realtime-drag-price-display-v1` (parent + iframe `chart.js`)  
**Native amend:** `HLM_HEDGE_STOP_NATIVE_AMEND=1`

**UI freeze:** Production browser verified 2026-12-05 — trading box, auto sync, realtime drag display. **No further UI work.**

**Monitor script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh` (read-only, unchanged architecture)

**Next REAL cycle worksheet:** `REAL_EXECUTION_VERIFICATION_CYCLE_WORKSHEET.md` (sections A–E; timing vs **6948 ms** fill→hedge baseline)

**Baseline logs:**

| Log | When |
|-----|------|
| `monitor_post_real_drawing_ownership_20261205T0922Z.log` | ownership deploy |
| `monitor_post_fast_hedge_dispatch_deploy_20261205T1020Z.log` | fast-hedge dispatch deploy |
| *(pending)* `monitor_post_real_execution_verification_*Z.log` | next personal REAL cycle |

**Prior automatic recovery (reference):** `d-6b9d95c75afa` → `HLM_SIM` / `DRAFT` (ownership lifecycle).

**Watch (execution only, not UI):** long fill → hedge conditional create (price chain), native hedge amend (same order id), partial TP **create** after hedge fill — **not** partial TP amend.