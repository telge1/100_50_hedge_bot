# HLM-LIVE-P7E — Reset Simulation Cleanup Fix

## Root cause

1. **`sim_reset`** only called `reset_bundle()` (deleted manual SIM lab JSON). It did **not** clear persisted **`hlm_exit_levels.json`**, return a workspace **snapshot**, or re-arm `SIM_FILLED` hedge hline metadata.
2. **Reset button (JS)** called `refresh()` only — not **`afterSimLabMutation()`** — so **`__researchRefreshOverlays`** never ran; chart overlays stayed until full reload.
3. After lab file removal, **`hlm_status`** fell through to **`resolve_simulation_snapshot()`** (dev scenario fixtures) instead of an idle **DRAFT** state, so position/BE/exit overlay builders still received stale SSOT. Fixed with a **reset tombstone** (`.reset` marker) so only an explicit **Reset Simulation** suppresses scenarios until the next SIM save.
4. **`append_hlm_exit_overlays`** could still attach exit overlays from synced exit state when status was effectively idle.

## Fix (minimal, SIM-only)

| Layer | Change |
|--------|--------|
| `hlm_manual_sim_service_v1.sim_reset` | `delete_exit_state`, `_rearm_sim_filled_lines`, return `snapshot` with `hlm` + `sim_lab` |
| `api.py` | Pass `get_workspace()` into `sim_reset` |
| `hlm_manual_sim_lab_v1` | Reset tombstone `mark_idle=True` on user reset; cleared on `save_bundle` |
| `hlm_hedge_service_v1.hlm_status` | Tombstone or empty lab file → `idle_manual_sim_draft()`; else dev scenario unchanged |
| `hlm_manual_sim_status_v1` | `idle_manual_sim_draft()` |
| `hlm_exit_state_v1` | `delete_exit_state()` |
| `hlm_exit_service_v1` | Skip exit overlays when `mode == DRAFT` and not `simulation` |
| `hlm_hedge_manager_v1.js` | Reset → `afterSimLabMutation` (snapshot + overlay refresh) |

**Boundaries:** No exchange writes; REAL store untouched; only SIM lab + SIM exit persistence + SIM-filled hline metadata for the symbol/setup.

## Tests

- `test_hlm_f0c_state_isolation_v1.py`: updated idle DRAFT expectation; added `test_sim_reset_clears_status_exit_state_and_overlays`.
- `research_charts/tests/test_hlm_*.py`: **passed** (full HLM regression in dashboard).

## Runtime / deploy

- Branch: `feature/ema-touch-structure-v2`
- Dashboard **before restart:** PID **1771844** (`app.py` on production tree)
- **Action:** restart dashboard on port **3000** after commit/push so disk matches runtime (no change to 3001/3002).
- **Exchange writes:** 0 (reset path is local SSOT only).

## UAT checklist (browser)

1. Simulate long + short → BE, Long TP, Short SL visible.
2. **Reset Simulation** → all five derived lines gone immediately (no reload).
3. Hedge Manager: DRAFT, qty 0, no BE/TP/SL.
4. Reload / symbol switch → lines stay absent.
5. New simulation → only new SIM overlays.

## Commit

See git log on `feature/ema-touch-structure-v2` for P7E commit hash after push.