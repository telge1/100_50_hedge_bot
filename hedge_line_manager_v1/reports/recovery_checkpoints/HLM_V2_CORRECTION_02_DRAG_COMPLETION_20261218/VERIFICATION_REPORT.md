# Correction 02 — independent verification report

**Verified:** 2026-12-18 (local, isolated; no production writes, no exchange, no service restart)  
**Artifact root:** `hlm-modular-v2-dev` checkpoint (see `CHECKPOINT.md`)

## Frozen manifest

- **Check:** All **1038** paths in `source_post.sha256` match production root hashes (production read-only).
- **Result:** PASS (0 mismatches).

## Diff approval

- **Check:** Candidate vs original = exactly **one** unified hunk in `hlmFinishNativeAmendDragUi`.
- **Artifact:** `manifests/approved_unified.diff`
- **Result:** PASS

## Execution chain review (`hlmFinishExitDragSyncUi` → `finishHlmExitDragSyncUi`)

| Concern | Finding |
|---------|---------|
| Uncertain overlay guard cleared? | **No.** `clearLiveDragPresentationOwned` clears `active` / `pending` / `pendingCommandRef` only; it does **not** touch `overlayGuard`. `noteLiveNativeAmendOutcome` already set `outcome: "uncertain"` before finish. |
| Unconfirmed amend marked confirmed? | **No.** Uncertain path passes `error` to `finishHlmExitDragSyncUi`; `syncNativeAmendConfirmedBinding` runs only on `ok === true` in `noteLiveNativeAmendOutcome`. |
| Confirmed exchange trigger authority overwritten? | **No** on uncertain branch (`!ok` + reconcile). |
| Foreign `commandRef` releases newer drag? | **No.** `clearLiveDragPresentationOwned` returns early when `pendingCommandRef !== commandRef`. |
| Duplicate unsafe amend enabled? | **No** new amend dispatch; only UI presentation teardown. |
| Reconciliation requirement removed? | **No.** Server `needs_reconcile` unchanged; guard stays `uncertain`; error string surfaces reconcile message in sync UI. |

## Targeted scenarios

| # | Scenario | Method | Result |
|---|----------|--------|--------|
| 1 | Uncertain amend: UI lock clears, exchange uncertainty remains | `verify_correction_02_drag_completion_node_v1.mjs` | PASS |
| 2 | Successful amend | Node harness `scenarioSuccessPathUnchanged` | PASS |
| 3 | Terminal failed amend | Node harness `scenarioTerminalReject` | PASS |
| 4 | Overlapping drag `commandRef` | Node harness `scenarioCommandRefProtection` | PASS |
| 5 | Rapid consecutive drags | `commandRef` ownership in same harness | PASS (foreign ref no-op) |
| 6 | Hedge fill after uncertain amend | Chain review: lock cleared → `scheduleProductiveOverlayRefresh` / `refreshRealState` no longer blocked by `live_drag_ui_lock` | **Partially unblocks** (see fingerprint note) |
| 7 | Partial TP / Re-Hedge / Close Rest | Handler order unchanged; `keep_pending: uncertain` only; role-specific refresh guard `!uncertain` preserved | PASS (static + node) |
| 8 | RESET / preview | No changes outside `hlmFinishNativeAmendDragUi` | PASS (no diff) |
| 9 | Applicable regression tests | See below | PASS (25) |

**Pytest (checkpoint):** `verify_correction_02_targeted_v1.py` — **5 passed**.

**Regression (frozen tree, no deploy):**

```
dashboard/research_charts/tests/test_hlm_native_amend_overlay_rebound_v1.py  (2 wiring tests)
dashboard/research_charts/tests/test_hlm_persistent_sync_busy_lifecycle_v1.py  (2 non-browser tests)
dashboard/research_charts/tests/test_hlm_partial_tp_native_amend_v1.py
dashboard/research_charts/tests/test_hlm_separation_p3_canonical_real_exit_overlays_v1.py
dashboard/research_charts/tests/test_hlm_trading_drag_role_price_isolation_v1.py
```

**Result:** **25 passed**.

**Pre-existing baseline drift (not introduced by C02):**

- `test_partial_tp_amend_records_outcome_before_finish` and `test_research_charts_finishes_exit_drag_sync_after_native_amend` search for a removed inline call shape (`hlmHandleRealNativeAmendExitDrag(..., "real_partial_tp_amend"`); frozen `research_charts.js` uses centralized handler calls at ~12597+.
- `test_browser_persistent_sync_busy_e2e` not run (Playwright browser gate; out of isolated verification scope).

## Fingerprint interaction (explicit, not fixed here)

After this correction alone, **`live_drag_ui_lock` no longer persists** through uncertain amend completion, so `scheduleProductiveOverlayRefresh` can dispatch again.

However, if a bind-time or post-amend `refreshRealState` already committed `_lastRealOrderMapFingerprint` while the lock was still held (tg10 pattern), subsequent productive refresh may still skip with `skip_reason: "unchanged_fingerprint"` until the fingerprint changes or a forced refresh path runs.

**Conclusion:** The **premature fingerprint consumption can still prevent Re-Hedge overlay delivery** after hedge fill even with C02 deployed. That requires the **separate, unapproved** fingerprint correction; C02 addresses only the stuck drag UI lock root cause.

## Safety regressions

None detected. No compensating guards added.