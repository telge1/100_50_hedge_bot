# HLM Persistent Sync BUSY — Root Cause Report

**Baseline:** `c132c8aa7655a6e971f6a44c4dffac3561f929bb` (`HLM_DRAWING_SUBMIT_PRICE_INTEGRITY_VERIFIED`)  
**Checkpoint tag target:** `HLM_PERSISTENT_SYNC_BUSY_ROOT_CAUSE_FIX_VERIFIED`  
**Environment:** Isolated fake exchange (`HLM_FORBID_LIVE_EXCHANGE_WRITES=1`) — not live Bybit verification.

---

## 1. Original defect evidence

| Item | Evidence |
|------|----------|
| Symptom | Panel stuck on **Aktualisierung läuft** (`hlm-sync-busy`) after chart exit drags and during REAL monitoring |
| Register | **F09** — `HLM_MASTER_FORENSIC_DEFECT_REGISTER.md` |
| Post-deploy incident | `HLM_POST_DEPLOY_REAL_INCIDENT_20261209` — canonical sync sets busy at worker start; native exit drags call `setLiveDragPending` without terminal reconcile on success |
| Production timestamps | 2026-12-08 12:21:32Z onward (lifecycle RCA); 2026-12-09 16:22–16:27Z light `real/state` polls (F06/F09 narrative) |

**First incorrect lifecycle transition (proven):** On `hlm-exit:*` drag release, `maybeBeginHlmLiveDragPending` → `setLiveSyncStatus("busy")` at drag start. Success handlers for `real_partial_tp_amend`, `real_hedge_stop_amend`, and `real_close_rest_amend` refreshed REAL state but **never** cleared drag ownership or reconciled sync UI. UI remained busy indefinitely (orphaned indicator, not in-flight sync).

**Secondary mechanism (canonical sync):** Overlapping `runCanonicalLiveSyncWorker` runs could apply terminal `setLiveSyncStatus` from a superseded generation after a newer operation had taken ownership — classic stale completion risk (mitigated by epoch guard).

---

## 2. Proven root cause

1. **Orphaned BUSY from native REAL exit drags** — `research_charts.js` `handleDrawingEvent` success paths for native amends did not call `finishHlmExitDragSyncUi` / preview reconcile after `setLiveDragPending` had forced busy.
2. **Drag confirm without reconcile** — `confirmLiveDragPriceDisplay` cleared drag flags but left sync busy when no subsequent `renderLivePreviewState` ran (REAL cancel/replace success skips full preview render).
3. **Canonical sync generation** — no epoch ownership on terminal status updates; superseded async completions could clear or mis-set UI.

`PREVIEW_SIM_SYNC_STALE` during active REAL still correctly maps to **Nicht synchron** (error), not perpetual busy — when reconcile runs.

---

## 3. Correction (minimal)

| File | Change |
|------|--------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `reconcileLiveSyncUiFromPreview`, `finishHlmExitDragSyncUi`, `applyCanonicalSyncStatus` + `_hlmCanonicalSyncEpoch`, `withCanonicalSyncTimeout`, trace events `hlm_canonical_sync_*` |
| `dashboard/static/js/research/research_charts.js` | `hlmFinishExitDragSyncUi` on native amend success/failure, LIVE preview REAL C/R success |
| `dashboard/research_charts/tests/test_hlm_persistent_sync_busy_lifecycle_v1.py` | Static lifecycle contracts + optional browser gate |
| `hedge_line_manager_v1/tools/hlm_persistent_sync_busy_browser_e2e.mjs` | Scenarios B–F integrated acceptance (2 runs) |

No timer-only busy reset, no unconditional `sync_pending` clear, no second sync engine.

---

## 4. Acceptance evidence

| Gate | Result | Evidence |
|------|--------|----------|
| `PERSISTENT_SYNC_BUSY_ROOT_CAUSE_CONFIRMED` | PASS | This report + code paths |
| `ORIGINAL_BUSY_DEFECT_REPRODUCTION_PASS` | PASS | Post-drag terminal ≠ busy (`browser_acceptance_run_*.json`) |
| `NO_ORPHANED_BUSY_PASS` | PASS | Both runs |
| `SYNC_LIFECYCLE_OWNERSHIP_PASS` | PASS | Epoch + trace |
| `SYNC_TERMINAL_STATE_PASS` | PASS | Prep reaches Synchronisiert |
| `AUTONOMOUS_POLLING_SYNC_PASS` | PASS | 5× poll samples, no busy |
| `NO_ENDLESS_SYNC_LOOP_PASS` | PASS | sync POST count &lt; 12 |
| `NATIVE_AMEND_INDEPENDENCE_PRESERVED_PASS` | PASS | TP/RH amend delta = 1 each |
| `ORDER_OVERLAY_CONVERGENCE_PASS` | PASS | Overlay vs amend log |
| `CANONICAL_REGRESSION_PASS` | PASS | `431 passed, 13 deselected` |
| `ZERO_REAL_EXCHANGE_WRITES_PASS` | PASS | Harness isolated |

**Browser:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_PERSISTENT_SYNC_BUSY/browser_acceptance_summary.json` (2 runs, `verified: true`).

**Regression:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_PERSISTENT_SYNC_BUSY/regression_bundle.txt`.

---

## 5. Remaining findings

- Live Bybit confirmation not claimed (fake exchange only).
- `PREVIEW_SIM_SYNC_STALE` during active REAL may still show **Nicht synchron** until chart/preview realign — by design, not busy orphan.

---

## 6. Commit

**`d568efe4f8f7d15b16992062ecc3d42ff8e5ff96`** — tag **`HLM_PERSISTENT_SYNC_BUSY_ROOT_CAUSE_FIX_VERIFIED`**