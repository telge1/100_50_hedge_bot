# HLM Central Engine P1D — Unified Chart Line Lifecycle

**Status:** `HLM_CENTRAL_ENGINE_P1D_UNIFIED_LINE_LIFECYCLE_READY_BROWSER_PENDING`  
**Base:** P1C `a2086ed8` → P1D commit on `feature/ema-touch-structure-v2`

## Changes

### 1. Preview drag unification
- `preview_drag_update_price` persists SIM chart hline via `sync_chart_hedge_hline_price`.
- Preview `trigger_price_exchange`, `sync_state`, readiness, prepared_orders refreshed.
- Response includes `workspace` snapshot; `research_charts.js` calls `applyWorkspace` after drag.
- REAL session: unchanged P1A/P1B `live_drag` → `execute_hedge_line_cr` after preview update (writes only on CR).

### 2. Chart assign without mock
- New `hlm_live_preview_line_lifecycle_v1.add_preview_line_from_chart` (real `sim_drawing_id`, no mock IDs).
- `merge_drawing_assign_into_preview` uses chart lifecycle; mock gate only on mock execution APIs.
- API: `HlmLiveExecutionForbidden` → **403** (not 500).

### Preserved
- P1C STALE guard, exchange conflict blocker, P1B 2s CR, manual-line policy.

## Browser (after deploy restart)
1. LIVE Preview aktiv → Linie ziehen → Chart- und Preview-Preis identisch (exchange-gerundet).
2. Hedge zuweisen → kein 500; Preview-Zeile mit echter Drawing-ID.
3. Erneutes Assign → idempotent, keine Duplikat-ID.

## Tests
```bash
PYTHONPATH=. .venv/bin/python -m pytest \
  dashboard/research_charts/tests/test_hlm_p1d_unified_line_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_p1c_preview_sync_v1.py \
  dashboard/research_charts/tests/test_hlm_p1a_cr_safety_v1.py -q
```

Recovery: `HLM_CENTRAL_ENGINE_P1D_POST`; rollback `HLM_CENTRAL_ENGINE_P1C_POST`.