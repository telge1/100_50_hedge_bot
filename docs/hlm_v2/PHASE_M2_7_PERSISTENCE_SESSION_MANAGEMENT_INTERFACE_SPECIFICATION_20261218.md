# HLM V2 — Phase M2_7: Architecture interface specification (read-only)

**Date:** 2026-12-18  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **READ_ONLY_ANALYSIS** only.  
**Canonical DEV:** `feature/hlm-modular-v2-v1` @ `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`.  
**Production byte authority:** `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`  
**Immutable recovery reference:** `b624027770272e868d131dd722fd29a9e4d2ddb8` (tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` where applicable)  
**Architecture audit anchor:** `524a489cb034c14bdcb0e59af897ddc4ee8613f0`

**Functional status (unchanged):** `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — this document is **interface analysis only**; not functional verification, not production acceptance, not M3 implementation approval.

**Preservation:** Extracted from operator-reviewed M2 interface analysis session (Cursor agent transcript `1f9db94e-b7f2-49ac-b37f-7cde2ad9d03f`). Wording preserved; do not treat as DEV_VERIFIED.

**STOP** — await joint architecture review before M3.

---

# M2.7 — Persistence and Session Management Interface Specification

## Task 1 — Persistence component inventory

**Legend:** **D** = durable file; **M** = in-process; **Proj** = derived projection; **Bridge** = legacy import shim to `src/hlm`.

| Component | Path | Function(s) | Input → Output | Storage | Mutation authority | Readers | Writers | Locking | Failure behavior |
|-----------|------|-------------|----------------|---------|-------------------|---------|---------|---------|------------------|
| **REAL session store (canonical)** | `src/hlm/persistence/real_session_store.py` | `load_real_session`, `save_real_session`, `mutate_real_session`, `persist_real_session_patch`, `session_path` | Doc / patch → JSON path or merged doc | **D:** `{SYMBOL}_{live_setup_id}_real_exec.json` under `HLM_LIVE_REAL_EXEC_DATA_DIR` or `user_data/hlm_live_real_exec_v1` | **Sole durable REAL writer** (per-path lock) | Worker bridge, APIs, coordinator ports, session class | Same | Per-file `threading.Lock`; dual-write in `_save_real_session_locked` | `HlmSessionRevisionStaleError`, `RealSessionPersistError`, `log_decision` on patch failure; enrich port missing → `RuntimeError` on load |
| **REAL store bridge** | `dashboard/research_charts/hlm_live_real_store_v1.py` | Re-exports store API | — | — | Delegates to canonical | All dashboard modules | Via canonical | Same | Same |
| **Atomic I/O** | `src/hlm/persistence/atomic_io.py` | `atomic_write_json`, `read_json` | Dict → tmp + `os.replace` | D | Called only from store | Store | Store | Atomic replace | Corrupt/missing read → `None` |
| **Session patch merge** | `src/hlm/persistence/session_patch.py` | `merge_session_doc_patch` | Patch → in-memory target | M | Merge rules (shallow replace; `order_map` deep-merge) | `mutate_real_session`, worker patch | Patch appliers | Under store lock | Skips `state_revision`/`updated_at` from patch |
| **Session revision** | `src/hlm/persistence/session_revision.py` | (used by store) | — | D field `state_revision` | Store increments on save | — | Store | Stale incoming revision → reject | |
| **Persistence runtime ports** | `src/hlm/persistence/real_session_runtime_ports.py` + `hlm_persistence_runtime_shim_v1.py` | Wires dual-write, trace, assert write | — | — | Hooks only | Store save | Shim at import | — | Missing assert → persist blocked |
| **Confirmed position store** | `src/hlm/positions/confirmed_store.py` | `confirmed_store_*` | Scope key + bundle | **M** process-global `_CONFIRMED_STORE` | `confirmed_runtime.ingest_*` only | Coordinator, gates, read APIs | Ingest only | Store lock inside module | Stale observation invalidate |
| **Confirmed runtime** | `src/hlm/positions/confirmed_runtime.py` | `ingest_rest_reconcile`, `ingest_position_hints`, `read_position_authority_bundle` | REST / WS hints | M (+ trace) | Ingest | Hedge tick, worker | Ingest | — | — |
| **PA → session projection** | `src/hlm/reconciliation/position_authority_integration.py` (bridge `hlm_position_authority_integration_v1.py`) | `persist_authoritative_position_authority`, `session_patch_from_position_authority` | Bundle → patch | D via `persist_real_session_patch` | Integration layer | Session readers | Worker / reconcile paths | Store lock | TG mismatch on patch; PA persist failure blocks economics |
| **Accounting ledger** | `hlm_setup_ledger_v1` / `hlm.accounting` + worker files | Fill replay, `HlmAccountingState` | WS executions | **D:** worker setup data + **Proj:** `session.accounting` | Fill handlers | BE, coordinator, status | `_persist_fills`, session updates | Worker + patch | Canonical economics block if diverges |
| **Order map** | Session field `order_map` | (no separate store) | logical ref → order metadata | D in REAL JSON | Submit/bind modules | P1HFG, coordinator, SM | Bind adapters, entry, hedge paths | Patch merge for `order_map` | — |
| **Lifecycle P1HFG** | `hedge_lifecycle_p1hfg` on session | `persist_lifecycle`, `merge_lifecycle` (`hlm_hedge_lifecycle_v1` + `src/hlm/core/state_machine/lifecycle_merge.py`) | Lifecycle dict | D | P1HFG / hedge modules | SM derive, UI | `persist_lifecycle` (in-memory assign only until save) | — | — |
| **Pending intent** | `pending_intent` on session | `stage_pending_intent_for_write`, `finalize_pending_intent_from_submit_out` (`coordinator_pending_intent.py`) | Action + submit_out | D | Coordinator TM | Gates, finalize | Stage/finalize (often `persist_real_session_patch`) | `mutate_real_session` port | Conflict → `HlmPendingIntentConflictError`; enforce on persist fail |
| **Trade generation** | `trade_generation` on session | `persist_monotonic_session_trade_generation`, clean-start | Int | D | Clean-start / session arm | PA scope, dedupe, coordinator | REAL START / clean-start | Patch TG check | Mismatch → `RealSessionPersistError` |
| **Central state dual-write** | `src/hlm/core/state_machine/snapshot_derive.apply_central_state_snapshot_dual_write` (bridge `hlm_central_state_snapshot_v1.py`) | Derives `hlm_main_state`, substates, meta | Session doc | **Proj** fields on D doc | Called from save hook + explicit sites | UI, coordinator (also re-derives on read) | Dual-write fn | — | Mutates dict in place |
| **Preview** | `hlm_live_store_v1.py` | `load_preview`, `save_preview` | Preview doc | **D:** `*_preview.json` (no store lock; direct write) | Preview writers | Chart, prepare, coordinator | `save_preview`, sync | `assert_hlm_state_write_allowed` | OSError → observability |
| **Worker status** | `hlm_worker_status_v1.py` | `save_worker_status` | Partial status dict | **D:** `user_data/hlm_worker/status.json` | Worker engine | Dashboard status | `_publish_accounting` | `fcntl` lock file | — |
| **Chart SIM drawings** | Chart `session.drawings` via `hlm_live_preview_sync_v1` | `session.persist_drawings()` | Drawing geometry | **D:** chart subsystem (separate from REAL JSON) | Chart UX | Preview rebuild | Drag/sync | Chart session | — |
| **Worker engine ledger** | `hlm_worker_engine_v1` | Apply fills, reconcile | WS | D worker paths | Worker | Accounting projection | Worker | `serialized_setup` during some paths | — |

---

## Task 2 — REAL session schema and field ownership

Single durable document per `{symbol}_{live_setup_id}` — **no new files, no schema split.**

| Field group | Representative keys | Created by | Updated by | Terminal / retire | Auth vs derived | Required after restart |
|-------------|---------------------|------------|------------|-------------------|-----------------|------------------------|
| **Identity & TG** | `symbol`, `live_setup_id`, `trade_generation`, `state_revision`, `updated_at`, `data_source`, `real_session_active` | REAL START / clean-start | Clean-start bump; each save bumps revision/time | RESET / clean-start clears `real_session_active` | **Auth** (TG); revision **meta** | TG + identity **yes**; active flag **yes** |
| **Strategy config (copy)** | `strategy` (subset), direction fields via enrich port | Preview bind / start | Rare session copies | RESET | Projection of preview | Helpful; refreshed from preview on load |
| **Primary entry** | `entry_submit_status`, `entry_*`, `order_map` entry row, pending entry flags | Entry submit | WS fill, confirm, terminal paths | S10 / RESET / flat lifecycle | **Auth** for submit state; map **auth** | **Yes** — order_map + entry status |
| **Position authority** | `position_authority` | PA ingest projection | `persist_authoritative_position_authority` | Flat reconcile / RESET | **Proj** of store (session copy) | **No alone** — refresh via REST/WS |
| **Accounting** | `accounting`, ledger-linked flags, `hedge_close_25_fill_confirmed*` | Fill replay | WS / post-fill reconcile | Trade retirement | **Auth** economics when canonical; else block | **Partial** — trust after reconcile, not blindly |
| **Hedge lifecycle** | `hedge_lifecycle_p1hfg` (`hedge_state`, `hedge_cum_filled_qty`, `hedge_order_id`, …) | P1HFG | Submit/fill transitions | S10 / RESET | **Auth** sub-states | **Yes** for orchestration continuity |
| **Partial TP** | `tp_state`, `tp_submitted_qty`, `tp_ack`, `first_tp_done`, omap hedge_close_25 | P1HFG / bind | Fill, exit coord | Archive / cancel | **Auth** | **Yes** |
| **Re-Hedge** | `rehedge_state`, `rehedge_*`, amend locks, omap `re_hedge_50` | Re-hedge modules | Submit/amend/fill | Cycle complete / cancel | **Auth** | **Yes** |
| **Close Rest** | `close_rest_state`, `close_rest_done`, `confirmed_hedge_entry_price`, locks | Close-rest exec | Fill/cancel/amend | Filled / superseded | **Auth** | **Yes** |
| **Initial TP** | Exit state files + session exit leg refs / initial TP order ids | Initial TP auth | Sync ticks | `exit_phase=dynamic`, arms | Mixed session + `hlm_exit_state` | Exit state load |
| **Dynamic BE** | `dynamic_exits_armed`, `exit_levels`, worker-published prepare (not session) | Auth + worker | Exit sync after auth | Trade flat | Session **auth** for executed legs; worker status **proj** | Armed flags |
| **Normal closure** | S10 fields, retirement markers, cleanup flags | `flat_position_lifecycle`, exit cleanup | Coordinator S10 | RESET | Derived + flags | After flat |
| **Order map** | `order_map` | Submit/bind | Amend/cancel/archive | RESET strips exchange ids on preview; session omap cleared on flat | **Auth** binding | **Yes** — must match exchange on resume |
| **Pending intent** | `pending_intent` | Coordinator stage | finalize on submit/fill | completed/discarded/cleared | **Auth** reservation | **Yes** if in-flight (blocks gates) |
| **Derived main state** | `hlm_main_state`, `hlm_order_substates`, `hlm_legacy_main_state_hint`, `hlm_state_snapshot_meta` | **Only** dual-write / save hook | Re-derived on each dual-write | — | **Derived** — never manual authority | Recomputed on load/save |
| **Execution confirmation** | `exchange_lifecycle_confirmations`, fill flags, `last_execution_fault` | Confirm paths | WS + REST | — | Evidence / diagnostics | Fault sticky until cleared |
| **Chart binding meta** | Keys in `order_map` + chart adapter fields on session | `bind_chart_line_to_exchange` | Demote on fill | RESET | **Auth** for binding | omap **yes** |

`persist_lifecycle` only assigns `session_doc["hedge_lifecycle_p1hfg"]` — **no disk** until `save_*` / `persist_real_session_patch`.

---

## Task 3 — Persistence mutation paths (summary)

| # | Event | Authoritative evidence | Mutation fn(s) | Changed fields | Persist | Consumers |
|---|--------|------------------------|----------------|---------------|---------|-----------|
| 1 | **REAL START** | Flat gate, clean-start assessment | `prepare_automatic_clean_start_*`, session arm | TG++, clean-start markers, lifecycle reset, `real_session_active` | `save_real_session` | Worker sync, coordinator |
| 2 | **Entry ACK/fill** | REST confirm / WS execution | Entry session methods, `finalize_main_*_open`, ledger | `entry_submit_status`, `order_map`, `accounting`, `pending_intent` | `save_real_session` / `persist_real_session_patch` | P1HFG, PA |
| 3 | **Hedge open ACK/fill** | Conditional confirm / position qty | `transition_hedge_from_submit`, P1HFG | `hedge_lifecycle_p1hfg`, omap | `submit_line_order` saves + worker `persist_real_session_patch`; dual-write in-memory mid-tick | Coordinator, chart |
| 4 | **Partial TP create/fill** | Trading-stop / fill event | P1HFG, `bind_partial_tp_*`, exit coord | `tp_*`, omap, flags | Patch after worker tick; dual-write after bind/fill | Exit coord, re-hedge |
| 5 | **Re-hedge create/amend/fill** | Submit/amend confirm | `hlm_live_rehedge_*` | `rehedge_*`, omap, locks | Patch / finalize pending | Exit coord |
| 6 | **Close rest *** | Eligibility + submit | `process_automatic_close_rest_v1` | `close_rest_*`, omap | Same | Exit coord |
| 7 | **Initial TP retirement** | Phase flags | Exit phase modules | `exit_phase`, session exit refs | Save on sync | Initial TP blocked |
| 8 | **Dynamic BE sync** | Coordinator auth | Worker bridge exit sync | Exit legs, `pending_intent`; worker status **only** for prepare projection | Session patch after writes | Chart overlays |
| 9 | **Native trigger amend** | Amend confirm | Native amend + `finalize_pending_intent` | omap prices, `pending_intent` | `persist_real_session_patch` | Chart |
| 10 | **Normal completion** | S10 eligibility, flat evidence | `flat_position_lifecycle`, cleanup | Lifecycle, omap, `hlm_main_state` via dual-write, retire TG | `save_real_session` | RESET readiness |
| 11 | **Safe RESET** | Flat gate (no manual-close scope) | RESET modules | Archive session/preview, drawings | `save_real_session`, preview discard | New trade |

**In-memory dict mutation:** P1HFG, submit handlers, and coordinator finalize mutate **`session_doc` in place** before persist.

**Derivation on persist:** `_save_real_session_locked` always runs `apply_central_state_snapshot_dual_write` (port) and bumps `state_revision` / `updated_at`.

**Redundant persistence (confirmed):** tg11 trace shows **227 `session_saved`** in ~7 minutes; hedge-create burst **7 saves in ~7 ms** (`11:44:03.425–432Z`) — **CONFIRMED_REDUNDANT** at volume level (same revision chain), not proven incorrect.

**Intermediate without disk:** P1HFG `apply_central_state_snapshot_dual_write` **without** `save_real_session` inside `hlm_hedge_execution_v1` — relies on worker `persist_real_session_patch(sess_doc)` (line ~1008). **STRUCTURAL_RISK_ONLY** if process dies between dual-write RAM and patch.

---

## Task 4 — Central state dual-write call sites (productive only)

| Call site | Persist follows? | Consumer before persist? | Extra field mutation? | Same input as save hook? | Lifecycle between calls? | Side effects | Remove impact? | Class |
|-----------|----------------|--------------------------|----------------------|--------------------------|---------------------------|--------------|----------------|--------|
| `real_session_store._save_real_session_locked` | Is persist | N/A | `hlm_main_state`, meta, normalize PI | Yes | No | `trace_session_persist` | Would lose derived cache on disk | **NECESSARY_PRE_PERSIST_PROJECTION** |
| `hlm_hedge_execution_v1` ~797 (hedge filled) | Worker patch same tick | Coordinator shadow reads **in-memory** `session_doc` possible | Same fields as hook | Same doc snapshot after lifecycle | Possible later branches same tick | None beyond mutate | Disk may miss if patch fails; RAM may differ until patch | **NECESSARY_PRE_PERSIST_PROJECTION** (in-tick UI/coord) / **CONFIRMED_REDUNDANT_MUTATION** vs hook on successful patch |
| `hlm_hedge_execution_v1` ~946 (partial TP bind) | Same | Same | Same | Same | Re-hedge may follow | — | Same | **CONFIRMED_REDUNDANT_MUTATION** if patch includes same doc (typical) |
| `hlm_hedge_execution_v1` ~1074 (exit coord fill) | Same | Same | Same | Same | — | — | Same | **CONFIRMED_REDUNDANT_MUTATION** |
| `flat_position_lifecycle.py` ~616 | `save` in reconcile flow | Flat gates | Clears snapshots after dual-write | Pre-save doc | — | Trace | Would stale `hlm_main_state` until next save | **NECESSARY_PRE_PERSIST_PROJECTION** |
| `hlm_hedge_open_cancel_v1` ~617 | **INSUFFICIENT_EVIDENCE** immediate save in snippet | S10 eval reads mutated doc | S10 eligibility side calc in `out` | Same session | — | `trace_emit` | S10 preview wrong until save | **STRUCTURAL_RISK_ONLY** |

Idempotent re-derivation **does not** prove safe removal (assignment constraint).

---

## Task 5 — Concurrency and persistence safety

| Mechanism | Owner | Behavior |
|-----------|-------|----------|
| **Per REAL file lock** | `real_session_store._lock_for_path` | Non-reentrant `threading.Lock`; serializes read-modify-write per `*_real_exec.json` |
| **serialized_setup** | `hlm_live_worker_queue_v1` | Per-setup **`RLock`**; HTTP submit + worker tick; nested acquire **no wait** when worker holds lock (Agent2) |
| **Coordinator `mutate_real_session`** | TM port → store | Same file lock |
| **persist_real_session_patch** | Store | Load disk → merge patch → save (revision bump) |
| **Trade generation** | Patch optional `expected_trade_generation` | Mismatch → `RealSessionPersistError` |
| **state_revision** | Store on save | Stale doc rejection |
| **Atomic write** | `atomic_write_json` | Tmp + replace |
| **Preview vs REAL** | Separate files/paths | Preview writes **do not** hold REAL store lock unless caller sequences both |
| **Worker lock file** | `hlm_worker.lock` | Worker singleton / heartbeat |
| **Lost update** | Patch merge reloads disk before merge | Full `save_real_session` without reload **can** overwrite if caller holds stale dict — **STRUCTURAL_RISK_ONLY**; **confirmed** mitigation for worker P1HFG via **patch** not blind save. **INSUFFICIENT_EVIDENCE** of production lost-update defect. |

**Lock contention:** Measured drag lock wait **not in preserved slice**; setup RLock nested in submit **not contention** (Agent2).

---

## Task 6 — Exchange confirmation → persistence (M2.6)

| Outcome | Typical `submit_out` | `pending_intent` | Session fields | Persist trigger |
|---------|---------------------|------------------|----------------|-----------------|
| REST ACK, conditional confirmed | `ok` true, `conditional_confirmed` | `acked` / `exchange_ack` | lifecycle pending, omap on bind | finalize → patch; submit `save_real_session` |
| ACK, confirm failed | `exchange_success` true, `ok` false (amend) or market quirk | `unknown` / `amend_unconfirmed` | lifecycle `*_UNKNOWN` | Reconcile loops |
| Unknown | `exchange_status_unknown`, confirm status | `unknown` | flags, blockers | Patch; may block dependent writes |
| Fill (WS) | `fill_confirmed` paths | `completed` | accounting, PA, flags | Worker patch / reconcile |
| Cancel confirmed | `terminal_confirmed` | `completed` / cancel outcomes | lifecycle terminal | Patch |
| Rejection | `ok` false | `discarded` | `*_REJECTED` | Patch |
| **Persist fail after exchange write** | Exchange already mutated | finalize may **raise** if enforcement on | **Disk stale** vs exchange | Operator reconcile; no auto rollback |

**Consumers of `ok` while ACK succeeded:** `finalize_pending_intent_from_submit_out` treats `out.get("ok")` OR `conditional_confirmed` as **acked** (lines 225–227). `transition_hedge_from_submit` uses **`conditional_confirmed`** for `HEDGE_PENDING_TRIGGER`. Lifecycle may advance on **ACK+conditional** before fill.

---

## Task 7 — Restart and recovery boundaries

| Layer | Contract | Trust after restart |
|-------|----------|---------------------|
| **Source recovery** | Git/tags (`b6240277`, etc.) | N/A to runtime session |
| **Durable REAL JSON** | Load via `load_real_session` + direction enrich | **order_map, lifecycle, pending_intent, TG** — trust structure; verify orders vs exchange |
| **PA store** | **Ephemeral** — rebuild from REST/WS ingest | **Do not trust** in-memory store across process restart |
| **session.position_authority** | Copy on disk | Trust **only after** fresh reconcile/hint ingest |
| **accounting** | On session + worker ledger | Replay/fills may be stale — **post-fill reconcile** required |
| **hlm_main_state** | Derived | Recompute via dual-write on first save or `build_central_state_snapshot` |
| **Preview file** | Independent | Rebuild from chart drawings + sync |
| **Worker generation** | Clean-start worker sync markers | Must match session TG on continue |
| **Pending intent in-flight** | On disk | Blocks coordinator until cleared/unknown |
| **Immutable recovery archive** | Out of scope | Not loaded by hot path |

No restart performed per assignment.

---

## Task 8 — Persistence timing evidence

| Evidence | Finding |
|----------|---------|
| tg11 **227× `session_saved`** | High churn; burst saves ~ms apart around hedge create — **not** attributed as latency cause |
| `11:44:02.639Z session_saved` vs hedge `order_plan` | Save **coincides** with submit path — persistence **not** the 2926 ms hole |
| **2926 ms** (M2.6 / Agent2) | Inside `submit_line_order` **before** `order_plan`; **no** attribution to `atomic_write_json` or dual-write (no trace in gap; `hedge_line_timing` absent from slice) |
| `trace_session_persist` | Logs before/after snapshots; **no** dedicated duration ms in payload |
| Post-manual-close reconcile loop | **450–900 ms** REST retry — reconciliation, not session write cost |

**INSUFFICIENT_EVIDENCE** to assign any measured trading latency to persistence IO.

---

## Task 9 — Component isolation and verification

| Area | Tests / artifacts |
|------|-------------------|
| Session store / revision / patch | `tests/hlm_v2/test_real_session_store.py` |
| Dual-write / SM | `test_hlm_central_state_snapshot_p3_v1.py`, `test_hlm_p6_integrated_state_machine_e2e_v1.py` |
| Pending intent | `test_hlm_trade_coordinator_p5_enforcement_v1.py`, execution trace tests |
| PA persistence | `test_hlm_tg20_position_authority_independence_v1.py`, `test_hlm_p1hec_flat_position_reconcile_v1.py` |
| Clean-start / TG / restart | `test_hlm_clean_start_*`, `test_hlm_real_clean_start_three_trades_v1.py`, `test_hlm_p5b_serialization_safety_v1.py` |
| E2E persist + trading | `test_hlm_final_e2e_functional_acceptance_v1.py`, clean-start full backend lifecycle |
| Atomic / stale | `test_real_session_store` revision tests |
| **Gaps** | Dedicated test for **P1HFG dual-write without immediate save**; persist failure after exchange ACK with enforcement off; preview non-atomic write vs REAL lock interleaving |

**Independent testing:** `real_session_store` + `merge_session_doc_patch` + dual-write fn on dict fixtures without exchange.

---

## Task 10 — Final specification (A–M)

### A. Productive persistence architecture

```mermaid
flowchart TB
    subgraph durable [Durable files]
        REAL["*_real_exec.json"]
        PREV["*_preview.json"]
        WRK["hlm_worker/status.json"]
        CHART[SIM drawings store]
    end
    subgraph canonical [src/hlm/persistence]
        STORE[real_session_store]
        ATOM[atomic_io]
    end
    subgraph memory [In-process]
        PA[_CONFIRMED_STORE]
        SESS[sess_doc dict in worker/API]
    end
    subgraph derive [Derivation on save]
        DW[apply_central_state_snapshot_dual_write]
    end
    SESS --> STORE
    STORE --> DW
    DW --> REAL
    STORE --> ATOM
    PA -->|persist_authoritative_position_authority| STORE
    PREV --> Chart
    WRK --> Worker
```

### B. Storage and mutation authority matrix  
See **Task 1** (REAL store = durable REAL authority; PA store = runtime authority with session projection; preview = plan authority; derived SM fields = derivation only).

### C. REAL session field ownership matrix  
**Task 2**.

### D. Normal trading event mutation sequences  
**Task 3**.

### E. Dual-write call-site classification  
**Task 4**.

### F. Concurrency and safety contracts  
**Task 5**.

### G. Exchange confirmation persistence semantics  
**Task 6**.

### H. Restart and recovery contracts  
**Task 7**.

### I. Existing timing evidence  
**Task 8** (+ preserved **2926 ms unresolved**, not persistence).

### J. Verification coverage  
**Task 9**.

### K. Interfaces that can remain unchanged

- `real_session_store` public API (`save` / `mutate` / `persist_real_session_patch` / paths).
- `merge_session_doc_patch` rules for `order_map`.
- Port wiring pattern (`hlm_persistence_runtime_shim_v1`, `hlm_live_real_store_v1` bridge).
- `apply_central_state_snapshot_dual_write` as the **only** writer of `hlm_main_state` / `hlm_order_substates`.
- `trace_session_persist` / `session_saved` observability contract.
- Separate preview file boundary.

### L. Confirmed discrepancies, structural risks, insufficient evidence

| ID | Type | Summary |
|----|------|---------|
| L-1 | **Confirmed** | Dual-write on **save hook** + up to **3× explicit** P1HFG calls per tick — redundant derivation (M1B F3). |
| L-2 | **Confirmed** | **227** session saves tg11 — redundant write volume. |
| L-3 | **Structural risk** | P1HFG dual-write in RAM before `persist_real_session_patch`; crash window. |
| L-4 | **Structural risk** | Preview `save_preview` without REAL file lock — interleaving with patch. |
| L-5 | **Structural risk** | PA **M** store empty on restart; disk `position_authority` may be stale until reconcile. |
| L-6 | **Confirmed** (tg11) | `hlm_main_state` vs `hlm_legacy_main_state_hint` mismatch — dual-write meta (`dual_write_mismatch`). |
| L-7 | **Insufficient evidence** | Whether hedge_open_cancel dual-write site always followed by save in same request. |
| L-8 | **Insufficient evidence** | Production lost-update via stale full-doc `save_real_session`. |

### M. Unresolved decisions (operator approval)

1. Collapse explicit P1HFG dual-write calls vs rely on save/patch hook only (F3).
2. Single persist per worker tick vs current multi-`session_saved` pattern.
3. Mandatory `expected_trade_generation` on all patches.
4. Unify preview + REAL critical sections or accept cross-file race.
5. Persist `hedge_line_timing` / save duration in trace for latency RCA (2926 ms).
6. Policy when disk session active but exchange flat (tg11) — retirement vs operator RESET.

---

**STOP — M2.7 ready for joint interface review.** No implementation plan.
