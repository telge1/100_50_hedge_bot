# HLM_REAL_DRAWING_OWNERSHIP_LIFECYCLE_FIXED

## Root cause (accepted)

- Stale `HLM_REAL` metadata on preview SIM drawing `d-6b9d95c75afa` blocked `assert_sim_source_drawing` on `POST /api/research/hlm/live/preview/drag`.
- `api_hlm_live_preview_drag` could return **HTTP 500** on validation (JSONResponse scoping / import handler).

## Fix

1. **`hlm_live_drawing_ownership_release_v1.py`** — fail-closed release of stale REAL hedge bindings after flat book + terminal order proof; integrated into `reconcile_flat_position_lifecycle_session` and `hlm_live_real_state` repair hook.
2. **`api.py`** — `JSONResponse` imported at handler top; validation → **400** + `revert_price`.
3. **`sync_preview_strategy_limit_from_prepared_bundle`** — canonical SIM-lab `pending_entry.limit_price` → `strategy.limit_price` on `live_get`.

## Tests

| Suite | Result |
|-------|--------|
| `test_hlm_real_drawing_ownership_lifecycle_v1.py` | 7 passed |
| `test_hlm_p1hec_flat_position_reconcile_v1.py` | 7 passed (regression) |
| `hlm_real_drawing_ownership_browser_e2e.mjs` | `pass: true` — stale `HLM_REAL` seed → repair → parent/iframe drag → preview `0.04528` |

```bash
cd dashboard && python3 -m pytest research_charts/tests/test_hlm_real_drawing_ownership_lifecycle_v1.py -q
node hedge_line_manager_v1/tools/hlm_real_drawing_ownership_browser_e2e.mjs
```

## Production note

- No production restart performed in this change set.
- Repair runs on existing **flat** sessions via `hlm/live/real/state` (`stale_real_drawing_repair`) and flat reconcile drawing release.