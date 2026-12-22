# HLM v2 Chart Performance P2 — trailing state refresh QA pending

**Status:** `HLM_V2_CHART_PERFORMANCE_P2_QA_PENDING`  
**Branch:** `feature/hlm-v2-chart-performance-refresh-dev` (local uncommitted P2 atop P1 checkpoint `8fce2935`)  
**Canonical `hlm-v2`:** unchanged at `deadae76`

## Package 2 only

`hlm_hedge_manager_v1.js` — `refreshRealState`:

- `_realStateTrailing` merge while in flight (latest symbol wins; `full` / `force_panel_refresh` / `worker_tick` / `pending_bind` OR-merged; skip flags AND-merged)
- `_realStateLastTradeGeneration` from applied session body
- Single async in-flight promise includes response apply; `finally` dispatches one trailing follow-up (demand-driven, no new timer/poll)

## Regression

```bash
node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js
node dashboard/tests/test_hlm_chart_p2_real_state_trailing_v1.js
```

| Evidence | Status |
|----------|--------|
| P1 Node (unchanged) | **PASS** |
| P2 Node (T2.1–T2.4 harness + wiring) | **PASS** |
| Browser / pool | **PENDING** |
| Push P2 commit | **NOT AUTHORIZED** |

Pool / orderbook / delta / market paths: **no changes**.

**STOP**