# HLM-F0C — Manual Simulation Single Source of Truth Report

**Status:** Fix implemented; **authenticated API integration verified** on `:3001` after restart. **No in-browser screenshot re-check** in this run.  
**Repository:** `spread_hlm_rebuild_dev`  
**Prod `:3000`:** unchanged.

## 1. Symptom (user F0B browser)

After successful Prepare Long (MANUAL_LAB_PREPARED, qty 1000, limit 0.05773, panel PnL 0):

| Layer | Observed |
|-------|----------|
| Panel | Correct prepared sim state |
| Chart | Legacy scenario overlays: ACTUAL LONG/SHORT AVG, COMBINED BE, LONG TP, SHORT SL |
| Chart | Missing LONG LIMIT @ 0.05773, missing PROJECTED BE |
| Action lines | `hedge_open_50` missing; three other hedge lines still listed |

## 2. Root causes (evidenced)

### R1 — Dual data path while manual lab engaged

**Sources today:**

| Consumer | Primary source when lab idle | When manual lab should win |
|----------|------------------------------|----------------------------|
| HLM Status API | `hlm_status()` → `resolve_simulation_snapshot()` → DOGE scenario **A** | `empty_pre_fill_status` / bundle ledger |
| Panel (post-prepare) | Often from **prepare response** `snapshot.hlm` | Same as status API |
| Overlays API | `composed_overlays` → `append_hlm_exit_overlays` → `hlm_status()` again | `build_manual_lab_chart_overlays` |
| Accounting / BE | `resolve_simulation_accounting()` → fixtures if no bundle fills | Bundle `replay_ledger` |

When `manual_sim_lab` store had **no** `pending_entry` on disk (empty `sim_lab/` or never persisted), `hlm_status` for overlays fell through to **scenario A** (long 10000 @ 0.06, short 5000 @ 0.058) while the panel could still show MANUAL_LAB_PREPARED from the last prepare response in the client.

**Proof (runtime, before fix, empty `sim_lab/`):**

- `GET /api/research/hlm/status?symbol=DOGEUSDT` → `mode: DRAFT`, scenario position sizes  
- `GET /api/research/overlays` → `combined_be`, `actual_long_avg`, `actual_short_avg`, `long_tp`, `short_sl`

**Proof (runtime, after prepare with persisted bundle):**

- `mode: MANUAL_LAB_PREPARED`, overlays → `long_limit_prepared` only (no scenario lines)

### R2 — Overlay lifecycle not replace-on-refresh for HLM

`append_hlm_exit_overlays` **appended** scenario exit overlays without stripping prior `hlm-exit:*` payloads. Chart `syncOverlays` removes by id only when the server omits an id; mixed generations could leave stale ids if the server alternated between scenario and lab payloads.

**Fix:** `strip_hlm_system_overlays()` before emitting the authoritative lab overlay set.

### R3 — Scenario still reachable with pending bundle

`resolve_simulation_snapshot` and `resolve_simulation_accounting` could still load **fixture A–G** whenever the on-disk lab bundle was missing, even if the UI had just prepared.

**Fix:** `blocks_dev_scenario(bundle)` / `manual_lab_ssot(bundle)` — scenario blocked whenever `pending_entry` or sim `fills` exist on the bundle.

### R4 — Prepare did not reset prior sim ledger

Re-preparing could leave old fills on the bundle (`should_use_empty_pre_fill` false) → status/overlays from previous cycle.

**Fix:** `prepare_entry` clears `fills`, `history`, `line_fills`, `order_intent_log`, `mark_price`.

### R5 — Missing Initial Hedge 50% line (not a filter bug)

Inspected dev persistency:

- `user_data_hlm_rebuild/drawings.json` contains **only** `hedge_close_25` (×2) and `re_hedge_50` — **no `hedge_open_50` row**.
- `list_hedge_lines` previously filtered `hedge_setup_id != registry setup`; current registry matches remaining lines — the open-50 line is **absent from storage**, not hidden by code. **No price reconstructed.**

**Fix (prevent future loss):** Removed strict `hedge_setup_id` filter so user-assigned lines stay visible if registry rotates.

### R6 — PROJECTED BE missing in user session

`empty_pre_fill_status` only projects BE when a **`hedge_open_50` action line** exists. Without that drawing, `combined_be.calculation_status` stays `pending_first_fill` → no PROJECTED overlay (by design).

## 3. Single source of truth (after F0C)

**Authority:** persisted manual sim bundle under  
`{HLM_DEV_USER_DATA_DIR}/…/sim_lab/{SYMBOL}_{sim_setup_id}.json`  
+ same `hlm_status()` output for panel, APIs, and overlays.

| Signal | Rule |
|--------|------|
| `manual_lab_ssot(bundle)` | `pending_entry` or `fills` present |
| Status | `MANUAL_LAB_PREPARED` (State A) or `MANUAL_LAB` (fills) — never scenario A–G |
| Overlays | `build_manual_lab_chart_overlays(status)` only; scenario overlays only when lab **not** engaged |
| Scenarios A–G | Still on disk for other symbols / when lab inactive — not deleted |

**State machine (overlays):**

| State | Panel | HLM overlays |
|-------|-------|----------------|
| A Prepared | long/short 0, PnL 0 | LONG LIMIT, optional PROJECTED BE |
| B Long filled | long > 0, short 0 | ACTUAL LONG AVG; no SHORT SL |
| C Hedge 50% | short > 0, BE ok | COMBINED BE, ACTUAL AVG both, LONG TP, SHORT SL |
| D/E | partial / re-hedge | Same pipeline via bundle ledger + `sync_exit_levels` |

## 4. Changed files

| File | Change |
|------|--------|
| `hlm_manual_sim_status_v1.py` | SSOT helpers, `status_from_manual_lab_fills`, `find_initial_hedge_line_price` |
| `hlm_manual_sim_lab_v1.py` | Prepare clears ledger; `simulation_lab_active` = engaged only |
| `hlm_hedge_service_v1.py` | SSOT branch in `hlm_status`; no setup-id line filter |
| `hlm_position_simulation_v1.py` | Block scenario when lab blocks |
| `hlm_simulation_accounting_v1.py` | Block fixtures when lab blocks |
| `hlm_sim_overlays_v1.py` | `strip_hlm_system_overlays`, `build_manual_lab_chart_overlays` |
| `hlm_exit_service_v1.py` | Lab vs scenario overlay routing |
| `tests/test_hlm_f0c_state_isolation_v1.py` | Integration: scenario → prepare → fill lifecycle |

## 5. Integration test results

`test_hlm_f0c_state_isolation_v1.py`:

1. **Scenario → Prepare:** fixture overlays (`actual_long_avg`, `combined_be`, …) replaced by `long_limit_prepared` + `projected_combined_be` only.  
2. **Fill lifecycle:** long-only → hedged; overlay kinds asserted per state B/C.

Full suite (`test_hlm*.py`), **five separate processes:**

| Run | Result |
|-----|--------|
| 1–5 | **162 passed** each |

## 6. Runtime verification (`:3001`, PID **1089667**)

| Step | Result |
|------|--------|
| Restart via `scripts/run_hlm_dev_dashboard.sh` | OK |
| `/api/health` | 200 |
| Overlays with **no** lab bundle | Scenario lines (expected when lab inactive) |
| Prepare Limit 0.05773 | `ok: true` |
| Overlays with lab engaged | `['long_limit_prepared']` only |
| `hlm/status` | `MANUAL_LAB_PREPARED`, `long_size` 0 |

**Browser verification:** **PENDING** — user should hard-reload; expect LONG LIMIT at 0.05773 and absence of scenario AVG/TP/SL until fill. Add `hedge_open_50` line for PROJECTED BE.

## 7. Blockers / user actions

| Item | Notes |
|------|--------|
| Initial hedge line | Draw **Open Hedge 50%** again — not in `drawings.json` |
| Stale chart after fix | Hard reload; ensure Prepare Long triggers `__researchRefreshOverlays` |
| Optional | `sim/entry/cancel` if test prepare on live DOGE should be cleared |

## 8. Out of scope (honored)

No live orders, no prod `:3000`, no MASTER_PLAN / Combined-BE formula change, no second sim engine, no commit/push.

**STOP.**