# Baseline failures (documented) — INITIAL_TP_PRICE_AUTHORITY_FIX run

**HEAD (candidate worktree):** `1ad59428` + local authority fix (uncommitted).

## Recorded failures (not attributed to this diff)

| Test | Symptom | Class |
|------|---------|-------|
| `test_hlm_real_be_exit_overlay_integration_v1.py::test_tg9_sync_persists_both_confirmed_legs` | `submit_trading_stop_prep` blocked (`HLM_FORBID_LIVE_EXCHANGE_WRITES`) | Test/env exchange-write guard |
| `test_hlm_real_be_exit_overlay_integration_v1.py::test_independent_native_exit_drag_paths` | same | same |

**127 passed** in mandatory section-1 bundle (including `test_hlm_tg22_chart_authority_restoration_v1.py`, `test_hlm_initial_tp_price_authority_fix_v1.py` **13/13**).

## Harness limits

- No browser E2E for this assignment.
- BE overlay pair requires live mock submit path; fails under standard pytest isolation flags used for LONG battery.