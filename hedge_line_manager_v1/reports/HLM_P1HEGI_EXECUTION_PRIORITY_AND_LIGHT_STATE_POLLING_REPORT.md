# HLM P1HE-GI — Execution Priority, Light State Polling & Immediate Overlay Cleanup

**Status:** `HLM_P1HEGI_EXECUTION_PRIORITY_AND_LIGHT_STATE_POLLING_PASS`  
**Basis:** P1HE-GH live audit (`HLM_P1HEGH_COMPLETE_PERSONAL_LIVE_EXECUTION_AUDIT`)  
**Production baseline (pre-deploy):** `ef0031a9`

---

## Summary

UI polling is decoupled from heavy exchange reconciliation. Default `live/real/state` traffic is **light** (session + coordination only, `exchange_snapshot_stale: true`). Full reconcile + worker tick runs only on explicit `full_state` / throttled panel timers. REAL cancel purges `long_limit_real` on the client immediately when terminal-confirmed, without waiting for the next full state poll. Execution timings (HTTP wall, amend/cancel marks) are appended to the REAL audit JSONL as `execution_timing` events.

Order engine, `serialized_setup`, inflight guards, and single-writer exchange semantics are unchanged.

---

## 1. State polling inventory & changes

| Caller | Before | After |
|--------|--------|-------|
| `hlm_hedge_manager_v1.js` `ensureRealPoll` (3 s) | Full `live/real/state` + worker | **Light** poll every **5 s**; full **without worker** every 8th tick; worker full every **20 s** |
| `refreshRealState` / `refreshRealStateLight` | Independent requests | **Single-flight** — concurrent calls share one in-flight promise |
| `research_charts.js` post-amend | Often full refresh | Unchanged paths; benefits from manager single-flight |
| Backend `live_real_state` default | Full REST + reconcile + worker | **Light** unless `full_state` / `reconcile` / `state_mode: full` |
| Overlapping full reconciles | Unbounded parallel | **Coalesced** — second caller gets light snapshot + `full_state_inflight: true` |

---

## 2. Execution priority / HTTP overhead

- **Amend** hot path unchanged (P1HE-G/GE).
- **`POST /api/research/hlm/live/start`** wrapped in `http_request_timing_scope`; timing persisted via `execution_timing` audit on completion.
- **Drawings REAL amend** + **line cancel** append `execution_timing` rows (HTTP + amend/cancel marks where active).
- Light polls avoid competing REST + reconcile on the default 5 s UI path (addresses P1HE-GH ~6.7 s HTTP−handler gap correlation).

---

## 3. START fast path

- `live_start`: when preview `sync_state == SYNCED`, use **`FINALIZE_SYNC`** instead of full fresh readiness (still fail-closed on validation).
- `execute_start`: reuse cached `exchange_snapshot_ref` when not `force_exchange_snapshot`; single open-order fetch when possible.
- After limit submit with `UNKNOWN_RECONCILIATION_REQUIRED`, **immediate** `sync_pending_entry_order_binding` with fetched open orders; upgrades to `EXCHANGE_ACCEPTED` when bind succeeds.

---

## 4. AMEND fast path

No replacement of amend logic; timing audit extended only.

---

## 5. Immediate overlay cleanup after cancel

- `research_charts.js`: `__researchPurgeHlmRealEntryOverlays` — strips `long_limit_real` (and matching-gen prepared) from all panes, bumps overlay fetch gen, syncs TRP via `chartApi.purgeHlmExitKind`.
- `hlm_hedge_manager_v1.js`: on terminal-confirmed cancel, purge **before** async overlay refresh.
- `chart.js`: `purgeHlmExitKind` / `countHlmExitKind` for registry cleanup.

---

## 6. Timing persistence

New: `hlm_execution_timing_audit_v1.append_execution_timing_audit` → `real_audit.jsonl` event_type **`execution_timing`**.

Captured fields: `http_request_timing`, `entry_amend_timing`, `entry_cancel_timing`, operation label, ok/released/writes; cancel rows also store `entry_cancel_timing` on `line_delete_cancel`.

---

## 7. Tests (isolated fake exchange)

| Suite | Result |
|-------|--------|
| `test_hlm_p1hegi_light_state_v1.py` | **PASS** |
| `test_hlm_p1hegf_entry_cancel_lifecycle_v1.py` (updated `full_state` where reconcile needed) | **PASS** |
| `test_hlm_p1hege_entry_coordination_v1.py` | **PASS** |
| `test_hlm_p1heg_real_entry_amend_fast_path_v1.py` | **PASS** |
| `test_hlm_p1hegi_browser_e2e_v1.py` — 3× prepare/start/**3 drags**/cancel/restart under parallel slow state polls | **PASS** |

Harness: `hlm_p1hegi_browser_e2e_harness_v1.py` (`P1HEGI_SLOW_STATE_MS` default 350 ms on full state).

---

## 8. Cache busters

- `research-hlm-p1hegi-priority-v1` / `hlm-p1hegi-priority-v1` (`research_charts.html`)
- `chart.js?v=hlm-p1hegi-priority-v1` (`pane.html`)

---

## Deploy

No production restart from Cursor. After approval: pull, restart `dashboard.service`, hard-refresh charts (busters above).

**Recovery tag:** `HLM_P1HEGI_EXECUTION_PRIORITY_AND_LIGHT_STATE_POLLING_PASS`