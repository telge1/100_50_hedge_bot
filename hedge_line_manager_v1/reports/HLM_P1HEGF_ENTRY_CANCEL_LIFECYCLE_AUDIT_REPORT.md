# HLM P1HE-GF — Entry Cancel & Stale Overlay Lifecycle Audit

**Status:** `HLM_P1HEGF_ENTRY_CANCEL_LIFECYCLE_AUDIT_COMPLETE`  
**Basis:** P1HE-GE / `be0b637e`  
**Scope:** Read-only audit + isolated fake-exchange tests (A–G). No production exchange writes, no prod restart.

**Hard guards (observed):** `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` respected for all Cursor-driven work.

---

## Executive summary

The **SIM “Cancel Entry”** path correctly clears the manual-lab prepared entry on the server and drops the **PREPARED** overlay when overlays are refreshed. **Reset Simulation** clears SIM lab artifacts and exit SIM state but **does not** touch an active **REAL** pending-entry session or its **REAL** chart overlay — matching the reported symptom (“limit line survived Reset Simulation”).

**REAL** exchange cancel is implemented on the backend (`POST /api/research/hlm/live/real/line/cancel` + `CentralOrderOperations.cancel_order`), but the **chart UX is incomplete**: there is **no** context-menu item to cancel a green **REAL** limit line, no dedicated REAL cancel button in the Hedge Manager, and **drawing delete** does not apply to system overlays (`long_limit_*`) without a `drawing_id`.

After a successful REAL cancel API call, **`cancel_line_order` removes `order_map` entries but does not run `atomic_release_mapped_entry`** unless a later **`live/real/state`** lifecycle reconcile runs. That can leave **pending ownership** and stale client state until polling/reconcile — a sync gap GE partially addressed for terminal cases but not for the hot cancel path.

---

## 1. Cancel-path audit matrix

| Entry point | Exists | Exchange writes | Overlay / session cleanup | Verdict |
|-------------|--------|-----------------|---------------------------|---------|
| **Cancel Entry** (`hlmSimCancelEntry` → `POST …/sim/entry/cancel`) | Yes | Clears SIM `pending_entry`; if REAL session active, also calls `cancel_main_entry_order()` (1 cancel per mapped order) | Refreshes overlays via `afterSimLabMutation` + `__researchRefreshOverlays`; no `chart_reload_recommended` on cancel | **PASS (PREPARED)** / **PARTIAL (REAL)** — REAL cancel is coupled to SIM-labeled button |
| **Reset Simulation** (`POST …/sim/reset`) | Yes | Purges mock sessions only; **no REAL exec cancel** | Purges SIM hedge drawings, exit state, lab JSON; `chart_reload_recommended: true` | **FAIL for REAL overlay** — REAL session + `order_map` unchanged |
| **Right-click PREPARED** | Context via `hlmSimFillTargetFromEvent` only | No menu item “Prepared cancel”; user must use Cancel Entry | N/A | **GAP** — no dedicated prepared cancel in menu |
| **Right-click REAL** | `hlmSimFillablePayload` **excludes** `long_limit_real` | No REAL cancel menu | N/A | **MISSING** — primary UX gap |
| **`POST …/live/real/line/cancel`** | Yes | Single `cancel_order` (not cancel-all) | Pops `order_map`, adds `disabled_line_refs`; **no atomic terminal release** in-session | **BACKEND PASS** — needs reconcile + UI |
| **`cancel_main_entry_order`** | Yes | Via `cancel_line_order(LIVE_ENTRY_REF)` | Sets `entry_cancelled` + `disabled_line_refs` | **PARTIAL** — still no `atomic_release_mapped_entry` |
| **`CentralOrderOperations.cancel_order`** | Yes (canonical) | 1 write when armed | Terminal poll via `resolve_order_terminal` | **PASS** when mock/history proves terminal |
| **Exchange reconciliation** | `live_real_state` → `reconcile_entry_lifecycle_session` / `reconcile_pending_entry_session` | Read + optional lifecycle writes | `atomic_release_mapped_entry` on confirmed terminal | **PASS** for external / terminal cancel |
| **Session cleanup** | Terminal reconcile | — | Clears `real_session_active`, bumps `entry_order_link_generation` | **Not invoked synchronously on UI cancel** |
| **Overlay cleanup** | Server: `strip_hlm_system_overlays` + rebuild; client: `__researchRefreshOverlays` | — | REAL overlay hidden when `entry_cancelled` or no map/pending | **PARTIAL** — client cache / iframe without reload |
| **Symbol guard release** | `_maybe_release_symbol_guard` in terminal reconcile | — | After session fully released | **Deferred** until lifecycle reconcile |
| **Parent / iframe coordination** | P1HE-GE `entry_coordination` + `__researchApplyHlmEntryCoordination` | — | Cancel does **not** bump coordination revision explicitly | **GAP** on cancel/reset |

---

## 2. PREPARED entry delete (expectation vs code)

| Expectation | Observation |
|-------------|-------------|
| Cancel Entry removes local prepared limit | `cancel_pending_entry` → `bundle.pending_entry = None` + `save_bundle` |
| Prepared overlay disappears | Server overlay absent after cancel (`test_a` **PASS**) |
| SIM entry state cleaned | `hlm_status` mode leaves `MANUAL_LAB_PREPARED` |
| LIVE preview invalidated | **Not explicitly** invalidated on SIM-only cancel; exclusivity rules suppress prepared when REAL pending |
| No exchange writes | **PASS** for prepared-only cancel |
| Hedge drawings preserved | **PASS** — only system overlays rebuilt |
| Reset leaves no stale prepared | **PASS** when no REAL session (`purge_sim_lab_artifacts` + delete lab file) |

---

## 3. REAL limit cancel (expectation vs code)

| Expectation | Observation |
|-------------|-------------|
| Right-click REAL → “REAL Limit Order stornieren” | **Not implemented** — REAL line not in sim-fill context menu |
| Dedicated REAL Cancel button | **Not present** — only `hlmSimCancelEntry` (SIM label) |
| Personal confirmation | REAL cancel API supports confirm flags; SIM button has **no** extra confirm for REAL side-effect |
| Single canonical cancel per order id | **PASS** via `cancel_setup_order` → `CentralOrderOperations.cancel_order` |
| No cancel-all | **PASS** |
| After confirmed cancel: overlay removed, session released, map archived, guard released | **PARTIAL** — map popped locally; **full release requires `live/real/state` lifecycle reconcile** |
| Partial fill → cancel rest | Fake-exchange test **PASS** (`test_e`) — reconcile path invoked |
| UNKNOWN / timeout | `cancel_line_order` may **drop `order_map` even when `terminal_confirmed` is false** (`test_f` documents dedup still blocks restart) — **ownership semantics fragile** |

---

## 4. External cancel on Bybit

Flow (verified in isolation):

1. Order disappears from open book (+ history shows `Cancelled` in fake OM).
2. Client or poll calls `POST …/live/real/state`.
3. `reconcile_entry_lifecycle_session` or `reconcile_pending_entry_session` runs.
4. `atomic_release_mapped_entry` archives terminal entry and clears pending ownership.
5. Overlay rebuild omits `long_limit_real`.

**PASS** (`test_c`, browser test **C**). No Reset Simulation or dashboard restart required **when state polling runs**.

---

## 5. Stale overlay — root cause (Reset Simulation + “cannot delete line”)

### 5.1 Most likely explanation for the user report

1. **REAL pending entry session** persisted in `hlm_live_real_exec_v1` (production `DOGEUSDT_*-live_real_exec.json`) while the user operated in the **Manual Simulation Lab**.
2. **`sim_reset` does not** load or clear REAL exec session, REAL `order_map`, or preview bind — only SIM lab, exit SIM state, mock sessions, and tagged SIM hedge drawings.
3. **`append_real_limit_entry_overlay`** continues to emit **`long_limit_real`** while `pending_entry_session_active` and/or `order_map[LIVE_ENTRY_REF]` remain.
4. **Chart “delete line”** targets **user drawings** (`drawing_id` required). System entry overlays have **no** `drawing_id`; context menu for REAL entry is **not** wired.
5. **P1HE-GC production audit** already showed **`no_pending_entry_ownership`** amends with stale `order_map` — same family: session/overlay desync, non-draggable REAL line, SIM reset ineffective.

### 5.2 Contributing factors

| Factor | Role |
|--------|------|
| Persisted REAL session / `order_map` | REAL line source of truth |
| SIM reset tombstone (`*.reset`) | Suppresses dev scenarios; **does not** clear REAL |
| LIVE preview `limit_price` | Can still supply fallback price in overlay builder |
| Client overlay cache / iframe registry | `sim_reset` recommends reload; **cancel entry does not** |
| `cancel_line_order` without `atomic_release_mapped_entry` | Server may still show REAL until reconcile |
| `entry_cancelled` flag only on `cancel_main_entry_order` | Line cancel API alone may leave ambiguous overlay rules |
| Async overlay responses | Mitigated by GE generation filter; cancel does not bump revision |

**Conclusion:** The observed “stuck limit line” after Reset Simulation is **expected under current design** when a **REAL** (or desynced REAL) pending entry exists; Reset Simulation is **SIM-scoped** and is not a REAL session reset.

---

## 6. Isolated tests (fake exchange only)

| Test | Description | Result |
|------|-------------|--------|
| **A** | Prepare → Cancel Entry → prepared overlay gone | **PASS** (API + browser server-side) |
| **B** | REAL START → `live/real/line/cancel` → overlay gone → restart allowed | **PASS** |
| **C** | External cancel → `live/real/state` → overlay cleared | **PASS** |
| **D** | Reset Simulation with open REAL order | **PASS** — 0 cancel writes, order still open, REAL overlay remains |
| **E** | Partial fill → cancel rest | **PASS** |
| **F** | UNKNOWN terminal on cancel | **PASS** — documents map drop vs dedup block (no false “safe to START”) |
| **G** | Three prepare/start/cancel cycles | **PASS** (with lifecycle reconcile helper in test) |

**Artifacts:**

- `dashboard/research_charts/tests/test_hlm_p1hegf_entry_cancel_lifecycle_v1.py`
- `dashboard/research_charts/scripts/hlm_p1hegf_browser_e2e_harness_v1.py`
- `hedge_line_manager_v1/tools/p1hegf_full_browser_e2e.mjs`

**Run:**

```bash
cd dashboard
PYTHONPATH=..:. python -m pytest research_charts/tests/test_hlm_p1hegf_entry_cancel_lifecycle_v1.py -q
```

---

## 7. Recommended implementation follow-up (not in GF scope)

Prioritized for a future **P1HE-GG** (or similar) after approval:

1. **Chart context menu:** `long_limit_real` → “REAL Limit Order stornieren” → confirmed `live/real/line/cancel` (`live-entry`).
2. **Hedge Manager:** Dedicated REAL cancel control (separate from SIM Cancel Entry).
3. **On successful terminal cancel:** call `atomic_release_mapped_entry` (or shared helper) from `cancel_main_entry_order` / `cancel_line_order`; bump `entry_coordination` revision; parent + all panes sync.
4. **SIM cancel / reset:** When REAL session owned, either block SIM reset with explicit copy or offer “REAL session unchanged” banner; never imply SIM reset clears REAL line.
5. **Do not** pop `order_map` until `terminal_confirmed` when status is UNKNOWN.
6. **Optional:** `chart_reload_recommended` or overlay generation bump on `sim_entry_cancel`.

---

## 8. Completion

| Item | State |
|------|--------|
| Cancel-path audit | Done |
| Stale overlay root cause | **Verified** (SIM reset ⊄ REAL lifecycle) |
| Isolated tests A–G | **PASS** |
| Production code changes | **None** (test/harness/report only) |
| Live exchange writes | **Zero** |

**Tag status:** `HLM_P1HEGF_ENTRY_CANCEL_LIFECYCLE_AUDIT_COMPLETE`