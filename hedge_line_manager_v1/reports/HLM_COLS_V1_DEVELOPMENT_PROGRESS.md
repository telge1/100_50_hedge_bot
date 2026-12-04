# HLM COLS V1 — Development Progress (isolated branch)

**Branch:** `feature/hlm-cols-v1-consolidated-chart-order-lines`  
**Status:** `IN_PROGRESS` — **not** `HLM_COLS_V1_CONSOLIDATED_CHART_ORDER_LINE_ARCHITECTURE_CANDIDATE_READY`  
**Production:** unchanged (`66e6f552`, MainPID `2577655`) — **no deploy**

## Completed in this checkpoint

| Area | Change |
|------|--------|
| **Drawing lifecycle (RC-01/02)** | Per-client `beginHlinePersistForClient` / `completeHlinePersistForClient`; deferred assign queue + auto `executeAssignRequest` after persist |
| **Assign UX** | `prepareHlmAssign` + `HlmHedgeManager.executeAssignRequest`; no 10s timeout as primary sync |
| **Refresh (RC-04 start)** | `requestOverlayRefresh` debounce + metrics hook; used on assign path |
| **Native hedge amend (flag OFF)** | `order_engine` optional `triggerPrice`; `submit_hedge_conditional_trigger_amend`; route when `HLM_HEDGE_STOP_NATIVE_AMEND=1`; **no CR fallback** on native path |
| **Cache buster (dev only)** | `hlm-cols-v1-chart-order-lines-v1` parent + iframe |
| **Tests** | COLS unit tests + 30-test slice green |

## Not done (required for CANDIDATE_READY)

- CDP/Performance browser baseline **before/after** (§2, §12) — **NOT_RUN**
- Full drag controller unification (§5) — partial (long limit untouched)
- SSOT stale-response guards (§8) — not implemented
- Lock split / snapshot diet (§9–10) — not implemented
- Hit-test / iframe `__HLM_*` (RC-03/07) — not implemented
- 20× first-click assign browser proof — **NOT_REPRODUCED**
- Full regression bundle (145+) — partial slice only
- Browser acceptance matrix §12 — open

## Safety

- `HLM_HEDGE_STOP_NATIVE_AMEND` defaults **off**
- No production restart, no live exchange writes from this work

## How to run isolation harness stub

```bash
python3 dashboard/research_charts/scripts/hlm_cols_v1_browser_baseline_harness_v1.py \
  --root /tmp/hlm_cols_v1_isolation
```