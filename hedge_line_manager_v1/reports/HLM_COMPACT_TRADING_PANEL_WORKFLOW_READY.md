# HLM — Compact trading panel workflow — ready

**Status:** `HLM_COMPACT_TRADING_PANEL_WORKFLOW_READY`  
**Date:** 2026-12-06 (UTC)  
**Cache buster:** `hlm-compact-trading-panel-workflow-v1`  
**Production deploy:** not executed (awaiting operator approval)

## Summary

- **PREPARE LONG** blue button in compact **Entry** section → canonical LIVE `prepare` + `sync` via `runCanonicalLiveSync` / `buildLivePreparePayload` (no exchange orders).
- Manual Simulation Lab **Prepare Long** refactored to shared `runSimLabPrepareLong()`; trade fields mirror into SIM fields (single operator source of truth in trading box).
- Lower dev blocks collapsed by default under **Details & Diagnose** (nested folds: technical P&amp;L/exit, SIM lab, LIVE preview, action lines).
- **RESET SETUP aftermath:** root cause fixed — `purge_sim_lab_artifacts_for_symbol` deleted `.reset` tombstones, re-enabling dev **scenario A** (10k/5k @ 0.06/0.058). Tombstones preserved; `mark_idle` runs after purge; `resolve_simulation_snapshot` respects reset pending; UI re-renders `snapshot.hlm` after reset.
- **Gate test:** `assess_safe_reset_flat_gate` fails closed under `HLM_TEST_ISOLATION_ACTIVE` (no production exchange reads in pytest).

## Root cause (operator evidence post-RESET)

| Symptom | Cause |
|---------|--------|
| LONG 10k @ 0.06, SHORT 5k @ 0.058, Mark 0.057, SIMULATION chip | Dev **scenario A** fallback in `resolve_simulation_snapshot` when no manual-lab file and no reset tombstone |
| Old action lines / BE / P&amp;L | Stale panel render + scenario snapshot; preview discarded but status still showed simulated legs |
| After fix | `idle_manual_sim_draft` — long/short **0**, no `data_source`, no example positions |

## Tests

| Asset | Result |
|-------|--------|
| `test_hlm_safe_reset_setup_v1.py` | PASS (incl. isolated gate + post-reset idle status) |
| `test_hlm_compact_trading_panel_workflow_v1.py` | PASS (Playwright subprocess) |
| Browser tag | `HLM_COMPACT_TRADING_PANEL_WORKFLOW_VERIFIED` |

## Operator (post-deploy)

1. Hard refresh `hlm-compact-trading-panel-workflow-v1`.
2. Flat check → **RESET SETUP** if needed → trading box should show **0** positions, no SIMULATION chip, no phantom BE/P&amp;L.
3. Set **Typ / Menge / Limit / Close Rest %** in the upper box → **PREPARE LONG** → assign hedge lines → sync → **START REAL** when valid.

## References

- Safe reset deploy: `HLM_SAFE_RESET_SETUP_DEPLOYED_READY.md`
- E2E: `hedge_line_manager_v1/tools/hlm_compact_trading_panel_workflow_browser_e2e.mjs`