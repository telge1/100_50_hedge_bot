# HLM_BASELINE_OPERATOR_SCALAR_SYNC_VERIFIED

**Status:** `HLM_BASELINE_OPERATOR_SCALAR_SYNC_VERIFIED`  
**Date (UTC):** 2026-12-06  
**Backend baseline:** `3606c161` (unchanged)  
**UI fix:** `hlm_hedge_manager_v1.js` canonical live-sync queue + entry-field drift guard  

## Finding (root cause)

After **full_hedge** assignment, debounced `runCanonicalLiveSync` could appear to do nothing while a **PREPARE LONG** click still updated qty/limit/offset.

| Layer | Result |
|-------|--------|
| **Backend** (`live_prepare` scalar patch + `live_preview_sync`) | OK — reproduces in pytest with SYNCED full_hedge; same as **d8ab3c6f** scalar path; **3606c161** `live_prepare_requires_full_transfer` does not block scalar edits when fingerprints match |
| **Productive UI** (`research_charts.html` + same `hlm_hedge_manager_v1.js`) | Bug was in **client coordination**, not backend or harness-only logic |
| **Operator E2E shell** | Uses production JS; exposed the race |

### Mechanism

1. **Stale inflight coalescing:** `runCanonicalLiveSync` returned the **in-flight promise** from assign-driven sync (qty 500). Callers awaiting a new sync still received the **old** sync result — not a fresh `buildLivePreparePayload` with edited fields.
2. **Late preview refresh:** `renderTradingBoxFromPreview` could **overwrite** trading-box fields from preview (500) after the operator edited qty, without scheduling another scalar sync.

`runOperatorLivePrepareLong` bypassed both issues by forcing SIM prepare + **structural** `force_refresh: true` prepare.

## Fix (minimal, no architecture change)

In `hlm_hedge_manager_v1.js`:

- **Serial canonical sync queue** — each `runCanonicalLiveSync` runs after the previous finishes (no dropped scalar payloads).
- **`entryFieldsDriftFromStrategy`** — do not clobber trading-box inputs when they differ from preview; **schedule** canonical sync instead.
- **Blur** on entry fields schedules canonical sync (operator tab-out path).

Scalar backend path (`force_refresh: false`, `live_prepare_requires_full_transfer` false) unchanged.

## Verification

| Check | Evidence |
|-------|----------|
| Pytest scalar after full_hedge + prepare + sync | `test_scalar_patch_after_full_hedge_prepare_and_sync` |
| Operator browser E2E (no second PREPARE LONG) | `hlm_baseline_prepare_transfer_workflow_browser_e2e.mjs` → tag `HLM_BASELINE_OPERATOR_SCALAR_SYNC_VERIFIED` |
| Regression bundle | `hlm_run_regression_bundle.sh` (245 tests) |

## Compare commits

| Commit | Relevance |
|--------|-----------|
| **1c16683a** | Recovery tag/docs only (no scalar regression in app SHAs) |
| **d8ab3c6f** | Canonical scalar `live_prepare` when `force_refresh: false` only |
| **3606c161** | Full transfer gate preserved; scalar patch when chart↔preview fingerprints match |
| **This tranche** | UI sync queue + drift guard only |

## Constraints

No deploy, restart, exchange writes, or hedge execution changes.