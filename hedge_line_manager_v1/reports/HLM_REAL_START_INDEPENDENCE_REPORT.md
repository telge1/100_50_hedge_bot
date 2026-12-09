# HLM — REAL START Independence Report

**Checkpoint tag (on success):** `HLM_REAL_START_INDEPENDENCE_VERIFIED`  
**Prior checkpoints (preserved):** `HLM_PRODUCTION_NATIVE_AMEND_INDEPENDENCE_VERIFIED` (`a341ebb7`), `HLM_REAL_PREPARE_DEPENDENCY_AUDIT_COMPLETE` (read-only)  
**Acceptance artifact:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_REAL_START_INDEPENDENCE/real_start_independence_acceptance.json`  
**Environment:** isolated fake-exchange harness only (`HLM_FORBID_LIVE_EXCHANGE_WRITES=1`) — **no live Bybit writes**

---

## 1. Objective outcome

Operators can configure a REAL trade on the **original** `live-charts/research` dashboard — REAL tab fields, LIVE-lane hedge assignments, automatic canonical LIVE prepare + exchange sync + validation — and reach **`ready_for_start === true`** with START enabled **without** SIM prepare, SIM session/worker, mandatory PREPARE LONG click, or SIM form fallback. UI START + confirmation still gates exchange submission. Two independent Scenario A runs passed with production bridge independence (`HLM_PRODUCTION_BRIDGE_INDEPENDENCE=1`).

---

## 2. REAL form isolation (`buildLivePreparePayload`)

| Area | Change |
|------|--------|
| Default REAL mode | `trade_fields_only` defaults **true** when `getOperatorUiMode(sym) !== "sim"` — SIM `#hlmSimQty` / `#hlmSimOrderType` used only in explicit SIM allowance. |
| Canonical sync worker | `runCanonicalLiveSyncWorker` always posts `buildLivePreparePayload(symU, { trade_fields_only: true })`. |
| Missing REAL qty | No LIVE prepare POST; validation blocker `invalid_planned_long_qty` / `real_trade_qty_missing`; START stays blocked. |
| SIM workflows | Unchanged — SIM lab paths still read SIM fields when mode is `sim`. |

**Audit:** operator `#hlmTradePrepareLong` already used `trade_fields_only: true`; canonical automatic sync now matches.

**Stale START guard:** `hlmLiveStartButtonEnabled` blocks when REAL trade fields **drift** from the last validated preview strategy (e.g. qty edit before re-sync). `clearEntrySyncPending` when fields match strategy after `renderLivePreviewState`.

---

## 3. Automatic LIVE preview chain

```
REAL trade fields (#hlmTradeQty, entry type, …)
  → scheduleCanonicalLiveSync / runCanonicalLiveSync
  → POST /api/research/hlm/live/preview/prepare (REAL payload only)
  → POST /api/research/hlm/live/preview/sync
  → renderLivePreviewState → ready_for_start
  → START enabled (no PREPARE LONG click)
```

LIVE chart assignments trigger the same canonical path via existing assign/sync hooks. Optional **PREPARE LONG** remains an explicit LIVE refresh (Scenario C) and is **not** required for START (Scenario A).

---

## 4. Browser acceptance (Scenarios A–D)

**Runner:** `hedge_line_manager_v1/tools/hlm_real_start_independence_browser_e2e.mjs`  
**Passive prepare capture:** `hlm_real_start_independence_net_audit.js` → `window.__HLM_E2E_NET_AUDIT`

| Scenario | Result | Notes |
|----------|--------|--------|
| **A** (×2) | **PASS** | No SIM prepare/session/worker; no `#hlmTradePrepareLong`; auto prepare + sync; UI START; ws-long-fill + ws-hedge-fill; TP/RH pointer drags; native amends |
| **B** | **PASS** | Seeded SIM qty/order type via DOM; empty REAL qty blocked; valid REAL qty in outgoing prepare bodies; SIM edits never appear in LIVE prepare payloads |
| **C** | **PASS** | Optional PREPARE LONG issues LIVE prepare only; mode stays non–SIM-lab |
| **D** | **PASS** | After READY, qty drift disables START until canonical sync restores READY |

**Evidence:** `real_start_independence_acceptance.json` (prepare POST bodies, gates, two full Scenario A traces).

---

## 5. Mandatory gates

All gates **PASS** with evidence in `real_start_independence_acceptance.json`:

`REAL_ONLY_FORM_ISOLATION_PASS`, `NO_SIM_FORM_FALLBACK_PASS`, `NO_SIM_PREPARE_PASS`, `NO_SIM_SESSION_PASS`, `NO_SIM_WORKER_PASS`, `NO_MANUAL_PREPARE_CLICK_PASS`, `AUTOMATIC_LIVE_PREVIEW_PASS`, `AUTOMATIC_SYNC_READY_PASS`, `REAL_START_NORMAL_UI_PASS`, `REAL_CONFIRMATION_PRESERVED_PASS`, `PREVIEW_INVALIDATION_PASS`, `OPTIONAL_PREPARE_COMPATIBILITY_PASS`, `AUTONOMOUS_OVERLAY_PASS`, `PHYSICAL_TP_NATIVE_AMEND_PASS`, `PHYSICAL_RH_NATIVE_AMEND_PASS`, `ORDER_OVERLAY_CONVERGENCE_PASS`, `CANONICAL_REGRESSION_PASS`, `ZERO_REAL_EXCHANGE_WRITES_PASS`.

---

## 6. Regression

```
bash hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh \
  <repo> hlm_real_start_independence \
  hedge_line_manager_v1/reports/recovery_checkpoints/HLM_REAL_START_INDEPENDENCE/canonical_regression_bundle.txt
→ 424 passed, 13 deselected
```

Targeted: `test_hlm_real_operator_form_isolation_v1.py`, `test_hlm_separation_p0_real_prepare_independent_v1.py` → **10 passed**.

---

## 7. Files touched

| File | Role |
|------|------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | REAL/SIM prepare isolation, canonical sync qty gate, START drift guard |
| `dashboard/templates/research_charts.html` | Cache-bust `hlm_hedge_manager_v1.js` |
| `dashboard/research_charts/tests/test_hlm_real_operator_form_isolation_v1.py` | Static isolation assertions |
| `hedge_line_manager_v1/tools/hlm_real_start_independence_browser_e2e.mjs` | Scenarios A–D acceptance |
| `hedge_line_manager_v1/tools/hlm_real_start_independence_net_audit.js` | Outgoing API audit hook |
| `hedge_line_manager_v1/tools/hlm_separation_p6b_original_dashboard_browser_e2e.mjs` | Export `assignLiveHedge` for reuse |

---

## 8. Remaining / out of scope

- Production deployment, restart, or live Bybit order placement — **not performed**.
- Price drift / persistent sync busy — **not investigated** (per task scope).
- **Live Bybit verification** — **not claimed**; evidence is fake-exchange browser acceptance only.

---

## 9. Commit and tag

**Commit:** `258ee43087ca6c5cd2d9446b3c8c594326b56eae`  
**Tag:** `HLM_REAL_START_INDEPENDENCE_VERIFIED`