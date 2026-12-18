# HLM V2 — Phase M2_3: Architecture interface specification (read-only)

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

# HLM V2 — M2.3: State Machine interface and state transition specification

Productive SM body: **`src/hlm/core/state_machine/snapshot_derive.py`** + **`lifecycle_merge.py`**. Bridge: `dashboard/research_charts/hlm_central_state_snapshot_v1.py` (re-export only).

---

## Task 1 — Existing State Machine architecture

| Function | Path | Input | Output | Dependencies | Side effects | Mutation authority |
|----------|------|-------|--------|--------------|--------------|-------------------|
| **`merge_lifecycle`** | `lifecycle_merge.py` | `session_doc` (reads `hedge_lifecycle_p1hfg`) | Normalized lifecycle dict (defaults + allowed keys) | None external | **None** (pure read/merge) | **Read-only**; does not write session |
| **`derive_hlm_main_state`** | `snapshot_derive.py` | `session_doc`, optional `open_orders[]` | `{main_state, flat, reasons[]}` | `merge_lifecycle`, `classify_flat_evidence`, `evaluate_s10_completed_eligibility`, `partial_tp_*`, `pending_entry_session_active`, `primary_side_from_session_doc`, strategy `initial_hedge_qty` | **None** (pure derive) | **None** |
| **`build_central_state_snapshot`** | `snapshot_derive.py` | `session_doc`, optional `open_orders` | `{schema, main_state, order_substates, flat_evidence, derivation_reasons, legacy_main_state_hint, dual_write_mismatch}` | `derive_hlm_main_state`, `build_order_substates`, `derive_legacy_main_state_hint` | **None** | **None** |
| **`apply_central_state_snapshot_dual_write`** | `snapshot_derive.py` | `session_doc` (mutated in place) | Same shape as `build_central_state_snapshot` | `build_central_state_snapshot`, `normalize_pending_intent` | Writes **`hlm_main_state`**, **`hlm_order_substates`**, **`hlm_state_snapshot_meta`**, **`hlm_legacy_main_state_hint`**, normalizes **`pending_intent`** | **Session RAM** (persist via `real_session_store` when save runs) |
| **`build_order_substates`** | `snapshot_derive.py` | `session_doc` | Nested substates: `entry`, `hedge_open`, `partial_tp`, `close_rest`, `rehedge` | `merge_lifecycle`, entry/order_map fields | None | None |

**Dual-write projection:** `apply_central_state_snapshot_dual_write` projects derive output onto `session_doc` (M1C: also called from `hlm_hedge_execution_v1`, flat lifecycle, and **every** `real_session_store` save).

**Productive consumers (derive / dual-write):**

- **`evaluate_trade_coordinator`** — calls `build_central_state_snapshot` each evaluation (`coordinator_evaluate.py` ~333).
- **`hlm_hedge_execution_v1`** — `persist_lifecycle` (mutation) then optional `apply_central_state_snapshot_dual_write`.
- **`real_session_store._save_real_session_locked`** — dual-write on persist.
- Chart/API/status readers — often read cached `session_doc["hlm_main_state"]` after last dual-write.
- Tests / trace helpers — `dual_write_trace_payload`.

**Not productive:** `CentralStateDerivationEvaluator`, `IntegratedCentralStateComposer` (harness; no dashboard import per M0/M1A).

**Separation:** **Derivation** = `merge_lifecycle` + `derive_*` + `build_*` (pure). **Lifecycle mutation** = `persist_lifecycle` + P1HFG/exit modules writing `hedge_lifecycle_p1hfg` and related session fields. **Persistence** = `save_real_session` / `mutate_real_session` (+ dual-write hook).

---

## Task 2 — Complete S0–S10 inventory

Constants: `src/hlm/core/state_machine/constants.py` (`S0_IDLE` … `S10_COMPLETED`).

| State ID | Name | Business meaning | Entry conditions (derive order) | Required evidence | Exit conditions | Successors |
|----------|------|------------------|----------------------------------|-------------------|-----------------|------------|
| **S0** | `S0_IDLE` | No REAL session and no pending limit-entry session | `not real_session_active` and `not pending_entry` (after S10 checks) | No active REAL | REAL start or pending entry created | S1, S2, S3+ via start |
| **S1** | `S1_PREPARED` | Pending limit-entry without REAL active | `not real_active` and `pending_entry_session_active` | `entry_submit_status` ∈ pending set + `order_map[live-entry]` ids | REAL armed / entry progresses | S2, S0 |
| **S2** | `S2_ENTRY_PENDING` | REAL active; entry ack but not position-confirmed | `entry_status` ∈ ACK-only / non-terminal without `_long/_short_confirmed_active` | `entry_submit_status`, order_map entry; qty may be 0 | `_long_confirmed_active` or `_short_confirmed_active` | S3_LONG / S3_SHORT, S9 |
| **S3_LONG** | `S3_LONG_CONFIRMED` | Primary long open (LONG-primary) | `_long_confirmed_active` before hedge branch | PA: `long_state==CONFIRMED_ACTIVE` **or** `long_q>0` **or** `ORDER_CONFIRMED`+`long_q>0`; qty from `_position_qtys` | Hedge started / qty asymmetry / TP | S4, S5, S6–S8, S9 |
| **S3_SHORT** | `S3_SHORT_CONFIRMED` | Primary short open (SHORT-primary) | `_short_confirmed_active` (mirror) | Same pattern for short leg | Hedge started | S4, S5, … |
| **S4** | `S4_HEDGE_PENDING` | Hedge open in flight or incomplete vs target | `real_active`, hedge started, cum \< target or states in submitting/pending/partial | `hedge_lifecycle_p1hfg.hedge_state`, `hedge_cum_filled_qty`, `initial_hedge_qty(long_q)` | `hedge_cum >= target` and `HEDGE_FILLED`/`PENDING_TRIGGER` | S5 |
| **S5** | `S5_HEDGE_CONFIRMED` | Hedge at target fill | `hedge_cum >= hedge_target` and `hedge_state` ∈ `{HEDGE_FILLED, HEDGE_PENDING_TRIGGER}` | Lifecycle cum qty + hedge_state | Partial TP activity | S6, S7, S8 |
| **S6** | `S6_PARTIAL_TP_PENDING` | Partial TP ack/active without full fill confirm | `tp_active` or `partial_tp_ack_without_fill` | `tp_state`, `tp_ack`, `first_tp_done`; **not** `partial_tp_fill_confirmed` | `partial_tp_fill_confirmed` | S7, S8 (if post-TP cycle) |
| **S7** | `S7_PARTIAL_TP_COMPLETE` | Partial TP fill confirmed; no close-rest/rehedge cycle yet | `partial_tp_fill_confirmed` and **not** `_post_tp_cycle_active` | `partial_tp_*` helpers, order_map/`exchange_lifecycle_confirmations`, lifecycle `TP_FILLED` | Close rest / rehedge cycle starts | S8, S9, S10 path |
| **S8** | `S8_HEDGE_CYCLE_ACTIVE` | Post–partial-TP cycle (close rest / re-hedge active or done) | `partial_tp_fill_confirmed` and `_post_tp_cycle_active` | `close_rest_state`, `rehedge_state`, `close_rest_done` | Flat / completion / S9 | S9, S10 |
| **S9** | `S9_EXIT_RECONCILIATION` | Abnormal / exit reconcile (e.g. long flat, short open LONG-primary) | `_exit_reconciliation_active` or long=0 short>0 (LONG-primary) or symmetric short-primary | PA flat evidence, `hlm_exit_reconciliation_active`, long-exit evidence | Flat both legs + S10 eligibility | S10, S0 (reset) |
| **S10** | `S10_COMPLETED` | Trade completed (terminal SM) | `evaluate_s10_completed_eligibility` **all pass** **or** retained completed when REAL off + both legs flat + `setup_completed` | **Strict:** both legs `CONFIRMED_FLAT`+qty 0, PA present, no pending intent, lifecycle terminal, **open_orders book all terminal**, trade lifecycle complete | Operator SAFE RESET / new trade gen | S0 via reset |

**Per-state columns (summary):**

| State | Primary position | Hedge position | Order status | Pending intent | Lifecycle substate | REST for SM transition | WS hints for SM |
|-------|------------------|----------------|--------------|----------------|--------------------|-------------------------|-----------------|
| S0–S1 | optional | N/A | entry map if S1 | — | default `HEDGE_PREPARED` | No | No |
| S2 | entry pending | — | entry non-terminal | can block S10 | hedge prepared | No for S2 itself | Indirect via qty if `current_*` set |
| S3* | leg active | short/long per side | open book optional S10 only | S10 | `HEDGE_PREPARED` | No | **`long_state`/`short_state`**, `current_*`/`observed_rest_*` for qty |
| S4–S5 | primary qty >0 | hedge cum / state | — | — | `hedge_state`, cum | No (lifecycle-driven) | No |
| S6–S8 | both legs typical | hedge leg | order_map TP/CR/RH fill flags | — | `tp_*`, `close_rest_*`, `rehedge_*` | **Partial TP fill:** exchange bindings / ledger flags, not PA REST | WS fills feed **ledger**, not direct SM field |
| S9 | asymmetric qty | — | — | — | varies | Often after REST/PA mismatch paths | PA leg states |
| S10 | both flat | both flat | **all** open orders terminal | **none** unresolved | terminal hedge/tp/cr/rh | **Yes** — `CONFIRMED_FLAT` + qty 0 per leg | Can set leg `CONFIRMED_FLAT` if `current_*` zero (see Task 4) |

**`trade_generation` in SM:** Used in `partial_tp_accounting_complete` (`hedge_close_25_fill_confirmed_generation`), `order_map`/`exchange_lifecycle_confirmations` row matching — **not** in main-state priority tree except via those flags.

**`confirmed_position_snapshot`:** **Not read** by `snapshot_derive.py` (grep: no references). S10 uses PA + open_orders + lifecycle, not that snapshot field.

---

## Task 3 — Lifecycle substates

Schema: `p1hfg_v1` in `session_doc["hedge_lifecycle_p1hfg"]`. **`persist_lifecycle`** (`hlm_hedge_lifecycle_v1.py`) is the single session writer for the blob; **mutators** set fields then call `persist_lifecycle`.

| Domain | Substates (constants in `lifecycle_merge.py`) | Primary writers | Relationship to `derive_hlm_main_state` |
|--------|-----------------------------------------------|-----------------|----------------------------------------|
| **Primary entry** | (not in lifecycle) — `entry_submit_status`, order_map `live-entry` | REAL session / entry modules | S1/S2 vs S3 via `_long/_short_confirmed_active` |
| **Hedge open** | `HEDGE_*` (`PREPARED` → `SUBMITTING` → `PENDING_TRIGGER` → `PARTIALLY_FILLED` → `FILLED`, etc.) | `hlm_hedge_execution_v1`, `transition_hedge_from_submit` (`hlm_hedge_lifecycle_v1`) | S4/S5 from `hedge_state`, `hedge_cum_filled_qty` vs target |
| **Partial TP** | `TP_*` | `hlm_hedge_execution_v1` (submit), partial TP bind/amend modules | S6/S7 via `partial_tp_fill_confirmed`, `tp_state`, `tp_ack` |
| **Re-Hedge** | `REHEDGE_*`, `REHEDGE_QTY_AMEND_*` | `hlm_live_rehedge_execution_v1`, qty amend modules | S6 (preplace), S8 via `_post_tp_cycle_active` |
| **Close rest** | `CLOSE_REST_*` | Close-rest execution modules | S8, S10 via `close_rest_done` + terminal states |
| **Dynamic BE** | **No lifecycle substate** | Worker `plan_dynamic_be_exit_sync` (projection); auth via coordinator `DYNAMIC_BE_EXIT_SYNC` | SM: no dedicated state; coordinator allows in S5–S8 when `_dynamic_be_exit_eligible` |
| **Trade termination** | `close_rest_done`, `setup_completed`, session `hlm_main_state` S10 | Full-trade closure, flat lifecycle, S10 eligibility | S10 gate in `evaluate_s10_completed_eligibility` |
| **SAFE RESET** | Clears session / archives; not a lifecycle enum | `hlm_safe_reset_setup_v1` (flat gate **REST**, no exchange writes) | Returns chart to prepared idle; **does not** call SM; new session → S0 |

**Order lifecycle vs position lifecycle:** `build_order_substates` exposes **order** substates (entry submit status, hedge/tp/cr/rh **lifecycle_state**). **Main state** merges **position** evidence (`classify_flat_evidence`, qtys) with **P1HFG lifecycle** flags.

---

## Task 4 — Position evidence semantics (SM vs coordinator)

### Fields consumed by **State Machine** (`snapshot_derive.py`)

| Field | Used? | How |
|-------|-------|-----|
| `long_state` / `short_state` | **Yes** | `_long/_short_confirmed_active`, `classify_flat_evidence`, S10 `long_confirmed_flat` / `short_confirmed_flat`, `authority_blocks_flat` |
| `current_*_qty` | **Yes** | `_position_qtys` after `observed_rest_*`; drives `long_q`/`short_q` in derive |
| `observed_rest_*_qty` | **Yes** | **Preferred** over `current_*` in `_position_qtys` |
| `last_confirmed_*_qty` | **No** in `snapshot_derive` | Not referenced |
| `freshness` / `data_validity` | **No** in SM | Not referenced |
| `confirmed_position_snapshot` | **No** | Not referenced |
| `trade_generation` | **Indirect** | `hedge_close_25_fill_confirmed_generation`, confirmation row matching in `partial_tp_*` / `rehedge_*` |

**Qty fallback:** If PA qty unknown, `session_doc.accounting` long/short qty (`_position_qtys` ~128–135).

**Coordinator write auth (separate):** `_authority_blocks_writes` on `long_state`/`short_state` ∈ `{UNKNOWN, READ_FAILED, STALE, CONFLICTING}` — **does not** use `freshness`. Blocks **write actions**, not derive.

**Coordinator exposure qty (separate from SM):** `coordinator_exposure_qtys` uses PA when `freshness in ("fresh", "hint_only")` and overrides with **`current_*_qty`** (`coordinator_action_evidence.py` 42–46). SM uses **`observed_rest_*` first**, then `current_*`.

### Hint-only influence on transitions (existing behavior; not classified as defect)

| Case | Hint-only can influence SM? | Mechanism |
|------|-----------------------------|-----------|
| **A. Primary entry eligibility** | **Indirect** | Coordinator uses `main_state` + `coordinator_exposure_qtys` (hint `current_*`). SM S2→S3 needs `_long_confirmed_active` (`CONFIRMED_ACTIVE` or qty>0). Hint `CONFIRMED_FLAT`+zero **prevents** S3; hint `CONFIRMED_ACTIVE` or qty>0 **enables** S3. If prior REST-confirmed bundle exists, `hint_qty_ignored_rest_confirmed` may keep qty from `last_confirmed_*` in store — session projection may still update on persist. |
| **B. Hedge Open eligibility** | **Via main_state** | Hedge open allowed in **S3**_* (coordinator); SM must be S3 not S2. Primary leg qty/state from SM `_position_qtys` + confirmed-active helpers. |
| **C. Hedge-filled (S5)** | **No direct PA** | **Lifecycle** `hedge_cum_filled_qty`, `hedge_state` only. |
| **D. Partial TP / Re-Hedge / Close Rest** | **Mostly lifecycle + order_map** | `partial_tp_fill_confirmed`, `tp_state`, `order_map` `exchange_status`, `exchange_lifecycle_confirmations` — **not** PA `freshness`. WS fills affect **ledger**, then flags. |
| **E. Terminal S10** | **Yes, conditional** | Needs `CONFIRMED_FLAT` **and** `long_q==0`/`short_q==0` from `_position_qtys`. Hint-only leg state `CONFIRMED_FLAT` with explicit zero on `current_*` can contribute; **also** needs open_orders terminal + lifecycle complete. **REST-confirmed flat** is the intended production path; S10 blocked if `authority_blocks_flat`. |
| **F. SAFE RESET** | **No SM** | `assess_safe_reset_flat_gate` uses **REST** flat gate — not `derive_hlm_main_state`. |

**Evidence:** `hint_apply.build_position_hints_bundle` (`freshness: hint_only`); `snapshot_derive._position_qtys` / `classify_flat_evidence`; `coordinator_exposure_qtys` explicit `hint_only` handling.

---

## Task 5 — Transition graph

```mermaid
stateDiagram-v2
  direction LR
  [*] --> S0_IDLE
  S0_IDLE --> S1_PREPARED: pending entry
  S1_PREPARED --> S2_ENTRY_PENDING: REAL + entry ack
  S2_ENTRY_PENDING --> S3_LONG_CONFIRMED: long confirmed
  S2_ENTRY_PENDING --> S3_SHORT_CONFIRMED: short confirmed
  S3_LONG_CONFIRMED --> S4_HEDGE_PENDING: hedge submit
  S3_SHORT_CONFIRMED --> S4_HEDGE_PENDING: hedge submit
  S4_HEDGE_PENDING --> S5_HEDGE_CONFIRMED: hedge at target
  S5_HEDGE_CONFIRMED --> S6_PARTIAL_TP_PENDING: TP ack/active
  S6_PARTIAL_TP_PENDING --> S7_PARTIAL_TP_COMPLETE: TP fill confirmed
  S7_PARTIAL_TP_COMPLETE --> S8_HEDGE_CYCLE_ACTIVE: CR/RH cycle
  S6_PARTIAL_TP_PENDING --> S8_HEDGE_CYCLE_ACTIVE: cycle + TP done
  S8_HEDGE_CYCLE_ACTIVE --> S9_EXIT_RECONCILIATION: asymmetry/exit
  S3_LONG_CONFIRMED --> S9_EXIT_RECONCILIATION: long 0 short gt 0
  S9_EXIT_RECONCILIATION --> S10_COMPLETED: S10 eligibility
  S8_HEDGE_CYCLE_ACTIVE --> S10_COMPLETED: flat + terminal
  S7_PARTIAL_TP_COMPLETE --> S10_COMPLETED: rare if all S10 gates pass
  S10_COMPLETED --> S0_IDLE: SAFE RESET / new lifecycle
```

**Verification class (evidence in repo only):**

| Transition region | Mock / unit | Personally REAL | Notes |
|-------------------|-------------|-----------------|-------|
| S0→S3 entry | Extensive `test_hlm_*`, e2e acceptance | **0bc51292** baseline REAL (DOGE) | Frozen baseline tag |
| S4 hedge open | Mock + e2e | **tg11** trace `HEDGE_OPEN_50` (C01–C03 partial) | M2.1 trace analysis |
| S6–S8 TP/RH/CR | Mock + e2e | **tg11** partial TP + re-hedge; Close Rest **not** in tg11 window | Partial only |
| S10 completed | Unit `evaluate_s10_completed_eligibility` | **Not** claimed on tg11 (session stuck S6 on disk) | Do not infer full REAL S10 |
| S9 exit reconcile | Unit + incident docs | tg11 manual-flat → reconcile loop | Not full lifecycle proof |
| SHORT-primary S3_SHORT path | Tests exist | **INSUFFICIENT_EVIDENCE** for personal REAL | Code supported |
| SAFE RESET | Tests | DISARMED gate tests | No exchange writes |

---

## Task 6 — Derivation and persistence

| Event | When |
|-------|------|
| **Main state derived** | Every `build_central_state_snapshot` / `derive_hlm_main_state` call |
| **Cached on session** | `apply_central_state_snapshot_dual_write` → `hlm_main_state`, `hlm_order_substates`, `hlm_state_snapshot_meta` |
| **Coordinator re-derive** | Each `evaluate_trade_coordinator` — **fresh** `main_state` (not cached session field) |
| **Lifecycle mutated** | P1HFG paths (`hlm_hedge_execution_v1` et al.) via `persist_lifecycle` → `hedge_lifecycle_p1hfg` |
| **dual_write** | (1) **Every** `real_session_store` save; (2) `hlm_hedge_execution_v1` ×3; (3) hedge open cancel; (4) flat lifecycle (M1C redundant intra-tick + save) |
| **Cached vs fresh consumers** | Coordinator: **fresh** snapshot. UI/API/trace: often **cached** `hlm_main_state` until next dual-write. Hedge tick may dual-write **before** save with same inputs |

---

## Task 7 — Final specification

### A. S0–S10 table
See **Task 2** (complete).

### B. Lifecycle substate table
See **Task 3** (all `HEDGE_*`, `TP_*`, `CLOSE_REST_*`, `REHEDGE_*` in `lifecycle_merge.py`).

### C. Transition graph
See **Task 5** (mermaid).

### D. I/O contracts

**Input contract (`derive_hlm_main_state`):**

- Required: `session_doc` dict (may be empty → S0).
- Optional: `open_orders` (list of exchange rows) — **required for S10** open-book confirmation when evaluating S10 path inside derive.
- Key session keys: `real_session_active`, `entry_submit_status`, `order_map`, `hedge_lifecycle_p1hfg`, `position_authority`, `pending_intent`, `trade_generation`, flags (`hedge_close_25_fill_confirmed`, `setup_completed`, …).

**Output contract (`build_central_state_snapshot`):**

- `main_state`: one of `ALL_MAIN_STATES`.
- `order_substates`: schema `p3_central_snapshot_v1` nested entry/hedge/tp/cr/rh.
- `flat_evidence`: from `classify_flat_evidence`.
- `derivation_reasons`: audit trail strings.
- `legacy_main_state_hint` / `dual_write_mismatch`: comparison only.

### E. Evidence dependency matrix (SM main_state)

| State | Position PA qty/states | Lifecycle | order_map / confirmations | open_orders | Session flags |
|-------|------------------------|-----------|---------------------------|-------------|---------------|
| S10 | both CONFIRMED_FLAT+0 | terminal | — | all terminal | setup_completed |
| S9 | asymmetric / exit | optional | — | — | exit reconciliation |
| S5–S8 | qty for guards | **primary** | partial_tp / rehedge | — | — |
| S3–S4 | confirmed active + qty | hedge_* | — | — | — |
| S2 | entry status | — | entry row | — | — |
| S0–S1 | — | — | entry for S1 | — | real/pending |

### F. Derivation vs mutation

| Responsibility | Owner |
|----------------|--------|
| Derive S0–S10 | `derive_hlm_main_state` |
| Derive substates | `build_order_substates` |
| Mutate lifecycle | P1HFG orchestration (`persist_lifecycle`) |
| Mutate PA / accounting | Reconciliation / worker (M2.2) |
| Project SM to session | `apply_central_state_snapshot_dual_write` |
| Authorize writes | Coordinator (uses fresh snapshot + PA block list) |

### G. Can remain unchanged (review)

- S0–S10 string IDs and `derive_hlm_main_state` priority order.
- `merge_lifecycle` schema merge rules.
- S10 `evaluate_s10_completed_eligibility` gates (including open-book terminal).
- `partial_tp_fill_confirmed` / `rehedge_exchange_fill_confirmed` composite evidence.
- Dual-write session field names.

### H. Unresolved (operator)

1. **SM vs coordinator qty:** SM prefers `observed_rest_*`; coordinator may use `hint_only` `current_*` — intentional divergence or align later?
2. **`confirmed_position_snapshot`:** Not SM input today; whether any consumer should treat it as SM evidence.
3. **S10 on partial REAL runs:** tg11 did not reach durable S10; eligibility rules vs operator manual flat.

### I. Verification coverage and limitations

- **Productive SM implementation:** single path SM-D (`snapshot_derive`) on production imports (M0/M1A).
- **Strong mock coverage:** snapshot derive unit tests, final e2e acceptance, coordinator matrix tests.
- **Personally REAL verified:** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` @ `0bc51292` (full chain historically); **C01–C03** tg11 **partial** REAL (hedge, partial TP, re-hedge, **not** global S10 baseline).
- **Not claimed:** SHORT-primary REAL, full S10 REAL completion, harness evaluator parity.

---

**STOP** — joint interface review. No implementation plan.
