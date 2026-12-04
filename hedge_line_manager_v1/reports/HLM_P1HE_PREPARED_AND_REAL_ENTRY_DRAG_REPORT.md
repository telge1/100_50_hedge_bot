# HLM P1H-E — Draggable Prepared & REAL Entry Line

**Production baseline (pre-P1H-E deploy):** `938ab8bc` (`HLM_P1HD_DEPLOYED_BROWSER_PENDING`)  
**Target status:** `HLM_P1HE_PREPARED_AND_REAL_ENTRY_DRAG_PASS`  
**Exchange writes by Cursor:** none

## Problem

After **Prepare Long**, `long_limit_prepared` appeared but chart hit-test / drag treated only `long_limit_real` (+ TP/SL) as movable. Overlay metadata had `draggable: false` and `locked: true`.

## Solution

### State A — PREPARED

| Layer | Change |
|-------|--------|
| `hlm_sim_overlays_v1.py` | Dashed **LONG LIMIT (PREPARED)** line, `draggable: true`; hide when `real_pending_entry.active` |
| `hlm_prepared_entry_drag_v1.py` | Drag end → SIM lab `pending_entry` + LIVE preview `strategy.limit_price` / `live-entry` line, revalidate; **0 exchange writes** |
| `hlm_exit_service_v1.py` | `long_limit_prepared` parse + drag → prepared handler |
| `chart.js` | Include `long_limit_prepared` in hit-test, pointer-down/up (tick rounding) |
| `research_charts.js` | `prepared_entry_drag` response → panel, sim price field, LIVE preview UI |
| `hlm_hedge_manager_v1.js` | Export `applySimEntryEstimate` for drag sync |

### State B — REAL PENDING

Unchanged P1H-D path: `long_limit_real` drag → `live_real_entry_amend` on release.

### State C — FILLED

`build_real_limit_entry_overlay` already omits open-entry overlay when terminal / no open row (no amend).

## Tests

- `test_hlm_p1he_prepared_entry_drag_v1.py` — **4 passed**
- P1H-D + P1H amend regression — **12 passed** (combined run)

## Browser checklist (operator, post-deploy)

- [ ] Prepare Long → dashed prepared line drags; no network until release
- [ ] Release → limit in panel + LIVE preview; **writes 0**
- [ ] REAL pending → solid green line; one amend on release
- [ ] No duplicate prepared + real lines when pending active

## Deploy

Dashboard **not** restarted in this step (operator approval).