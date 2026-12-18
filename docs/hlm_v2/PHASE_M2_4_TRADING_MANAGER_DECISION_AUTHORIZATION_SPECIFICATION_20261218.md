# HLM V2 — Phase M2_4: Architecture interface specification (read-only)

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

# HLM V2 — M2.4: Trading Manager decision and authorization specification

---

## Task 1 — Trading Manager architecture

| Component | Path | Input | Output | Dependencies | Consumers | Side effects | Mutation authority |
|-----------|------|-------|--------|--------------|-----------|--------------|-------------------|
| **`evaluate_trade_coordinator`** | `src/hlm/core/trading_manager/coordinator_evaluate.py` | `session_doc`, `symbol`, `live_setup_id`, optional `accounting_long/short`, `open_orders`, `open_orders_snapshot_ok`, `preview`, `source_path` | `{version, main_state, snapshot, primary_next_action, primary_reason, allowed_actions[], blocked_actions[], authority_blocked, long_qty, short_qty, writes_performed_by_coordinator: 0}` | `build_central_state_snapshot`, `merge_lifecycle`, `coordinator_exposure_qtys`, `_authority_blocks_writes`, `economics_action_blocked`, partial-TP/rehedge helpers, `evaluate_s10_completed_eligibility` | Gate, shadow, diagnostics, API | **None** (pure decision) | **None** |
| **`require_coordinator_write_authorization`** | `coordinator_write_authorization.py` | Same + `action`, `stage_pending` (default True) | `{authorized, enforcement, action, action_id?, pending_intent?, reason?, coordinator?}` | `evaluate_trade_coordinator`, `stage_pending_intent_for_write`, `trade_coordinator_enforcement_enabled` | All productive exchange-write paths that call the bridge | **If enforcement on:** `mutate_real_session` reserves `pending_intent`; trace bind | **Session** via `stage_pending_intent_for_write` only when enforcement **on** |
| **`coordinator_exposure_qtys`** | `coordinator_action_evidence.py` | `session_doc`, optional accounting overrides | `(long_q, short_q)` Decimal | PA `freshness` in `("fresh","hint_only")` → `current_*_qty`; else `session_doc.accounting` | `evaluate_trade_coordinator` gates | None | None |
| **`_authority_blocks_writes`** | `coordinator_evaluate.py` | `session_doc.position_authority` | `(bool, reason)` | PA `long_state`/`short_state` ∈ `{UNKNOWN, READ_FAILED, STALE, CONFLICTING}` | `allow()` wrapper for `_WRITE_ACTIONS` | Blocks **write** actions only | None |
| **Pending intent** | `coordinator_pending_intent.py` | action, action_id, submit_out, fills | status transitions on `session_doc.pending_intent` | `mutate_real_session`, `persist_real_session_patch`, ports | Post-gate submit/fill paths | Persist patch / mutate | **Session** `pending_intent` |
| **Action selection** | Inside `evaluate_trade_coordinator` | `main_state` branch | `primary_next_action` + `allowed_actions` | SM snapshot + lifecycle | Orchestration (hint only) | None | None |
| **Action-specific authorization** | `allow()` / `deny()` per `main_state` + cross-cutting blocks | — | per-action rows with `action_id` | book_ok, auth_block, economics, pending | `require_coordinator_write_authorization` matches `allowed_actions` | None | None |

**Enforcement flag:** `trade_coordinator_enforcement_enabled()` ← `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`. Default **`0`**: gate returns `{authorized: True, enforcement: "off"}` **without** staging pending intent (`coordinator_write_authorization.py` 66–77).

**Bridge:** `dashboard/research_charts/hlm_trade_coordinator_v1.py` re-exports canonical symbols + runtime port wiring.

**Separation:** **Decision** = `evaluate_trade_coordinator`. **Reservation** = `stage_pending_intent_for_write` (enforcement on). **Execution** = `HlmLiveRealExecutor` + P1HFG/entry/exit modules (separate `real_execution_armed` / exchange-write guards).

---

## Task 2 — Complete action inventory

**Exact identifiers** (`coordinator_evaluate.py` 64–81):  
`WAIT` (not in `_WRITE_ACTIONS`), `MAIN_LONG_OPEN`, `MAIN_SHORT_OPEN`, `HEDGE_OPEN_50`, `HEDGE_CLOSE_25`, `RE_HEDGE_50`, `HEDGE_CLOSE_REST`, `OPENING_HEDGE_CANCEL`, `REHEDGE_QTY_AMEND`, `CLOSE_REST_CANCEL`, `ENTRY_LIMIT_AMEND`, `ORDER_TRIGGER_AMEND`, `DYNAMIC_BE_EXIT_SYNC`, `INITIAL_LONG_TP_SYNC`, `INITIAL_LONG_TP_SETUP_COMPLETION`, `TRADE_EXIT_ORDER_CLEANUP`, `DL007_SHORT_REMAINDER`, `CLOSE_REST_QTY_AMEND`.

### Decision matrix (productive definitions; `WAIT` = no write)

| Action | Allowed main states (typical) | Lifecycle / evidence | Position (coordinator qty) | Order evidence | Pending intent | Auth result | Execution consumer |
|--------|--------------------------------|----------------------|----------------------------|----------------|----------------|-------------|-------------------|
| **MAIN_LONG_OPEN** | S0/S1 (prepared, no pending entry), not S2 in-flight | entry not in flight | book_ok; not auth-blocked | open book ok | blocks duplicate same action; unknown blocks same | allowed row → gate | `hlm_live_real_session_v1` REAL start |
| **MAIN_SHORT_OPEN** | same (short-primary) | same | same | same | same | gate | session start |
| **ENTRY_LIMIT_AMEND** | pending entry + book_ok | pending limit session | — | mapped entry | amend family | gate | entry amend modules |
| **HEDGE_OPEN_50** | S3_LONG/SHORT_CONFIRMED; S4 retry if `HEDGE_REJECTED` | `hedge_state` prepared/rejected; not in-flight | primary/hedge leg qty > 0 | book_ok | in-flight blocks | gate | `process_p1hfg_tick` hedge submit |
| **INITIAL_LONG_TP_SYNC** | S3, S4 (+ cross-cutting long>0, no short) | initial TP phase | long>0, short==0 | book_ok | economics N/A | gate | initial TP / trading-stop path |
| **HEDGE_CLOSE_25** | S5; S6; S8 reuse | tp not in flight (varies) | hedge leg | book_ok; partial TP gates | — | gate | `process_p1hfg_tick` partial TP |
| **RE_HEDGE_50** | S6 (ack+binding); S8 | rehedge_state idle / cycle | partial TP evidence | book_ok | — | gate | `hlm_live_rehedge_execution_v1` |
| **HEDGE_CLOSE_REST** | S7; S8 | partial TP fill confirmed | hedge leg | book_ok | — | gate | `hlm_live_close_rest_execution_v1` |
| **REHEDGE_QTY_AMEND** | S8 scenario B | close rest filled + RH active | exposure | close rest order | amend | gate | rehedge qty amend |
| **CLOSE_REST_CANCEL** | S8 scenario A | rehedge fill obsoletes CR | book_ok | — | — | gate | cancel path |
| **CLOSE_REST_QTY_AMEND** | S8, `CLOSE_REST_ACTIVE` | close rest active | short exposure | mapped order | amend | gate | close rest qty amend |
| **ORDER_TRIGGER_AMEND** | S3–S8 REAL active | — | — | mapped owned order | amend | gate | native trigger amends |
| **DYNAMIC_BE_EXIT_SYNC** | S5–S8 (not short-primary deny in S5) | `_dynamic_be_exit_eligible` | long+short from coordinator qtys | book_ok | economics must pass | gate | `hlm_live_real_dynamic_be_authorization_v1` |
| **INITIAL_LONG_TP_SETUP_COMPLETION** | long_q<=0; S2,S3–S9… | setup completion rules; may use **confirmed_position_snapshot** | long flat | book_ok | — | gate | initial TP completion |
| **OPENING_HEDGE_CANCEL** | **S9** (usable PA for cancel) | exit reconcile | long flat policy | book_ok | — | gate | hedge cancel paths |
| **TRADE_EXIT_ORDER_CLEANUP** | S9; also both flat S≠S10 | terminal cleanup | both flat (late rule) | book_ok | — | gate | exit cleanup |
| **DL007_SHORT_REMAINDER** | S9; S6–S8 long≤0 short>0 | remainder recovery | long≤0 short>0 | book_ok | economics | gate | remainder handler |
| **WAIT** | any | — | — | — | — | n/a | orchestration idle |

**Global denials:** `main_state == S10_COMPLETED` → deny hedge/TP/RH/CR/BE/initial TP (372–376). `auth_block` → deny all `_WRITE_ACTIONS` with `* reason`. `pending_intent_in_flight` per `_pending_blocks_action` (unknown blocks same action only).

---

## Task 3 — Action priority and sequencing

**Priority order (within one `evaluate_trade_coordinator` call):**

1. Compute `main_state` (SM-D).
2. Branch on `main_state` sets **primary** (`primary_next_action`, default `WAIT`).
3. Append cross-cutting **allows** (order trigger amend S3–S8; dynamic BE S5–S8; initial TP setup completion; exit cleanup; DL007; close-rest qty amend).
4. If `primary` ∉ `allowed_actions`, demote to `WAIT` (`primary_demoted_not_in_allowed_set`).

**Orchestration vs coordinator:** P1HFG **does not** call `evaluate` to pick work; it runs **fixed tick logic** (hedge open → partial TP → re-hedge/close-rest branches) and calls **`require_coordinator_write_authorization` per attempted write** (`_coordinator_exchange_gate`). Coordinator **primary_next_action** is advisory for shadow/API; **enforcement** is per-requested `action`.

**Actions per worker tick:** `process_p1hfg_tick` may perform **multiple** exchange writes in one tick (`writes += …` at multiple sites; docstring: hedge open + partial TP). Each gated write calls authorization separately. **Not** one-action-per-tick globally.

**Complementary (not proven duplicate):** P1HFG lifecycle transitions (`persist_lifecycle`), position-reconcile blockers (`dependent_position_writes_blocked`), hedge_execution_status env gates, executor `real_execution_armed`, chart bind/reconcile — **execution/safety**, not coordinator duplicates.

**Pending / unknown:** `status == unknown` → `_pending_blocks_action` blocks **same** action only (248–250); `stage_pending_intent` conflicts raise `HlmPendingIntentConflictError`. `status == acked` may allow different action (`_assert_no_conflicting_pending` 59–60).

**Shadow:** `HLM_TRADE_COORDINATOR_SHADOW` default on — `run_trade_coordinator_shadow_for_p1hfg` compares legacy vs coordinator without writes (M1A).

---

## Task 4 — Position evidence discrepancy (M2.3 consequences)

**Rules (source):** SM `_position_qtys` prefers `observed_rest_*` then `current_*` (`snapshot_derive.py` 112–125). Coordinator `coordinator_exposure_qtys` uses `current_*` when `freshness in ("fresh","hint_only")` (`coordinator_action_evidence.py` 42–46). SM **ignores** `freshness`, `last_confirmed_*`, `confirmed_position_snapshot`.

| Case | Reachable? | main_state (typical) | Coordinator long/short | Allow example | Auth | Downstream | Write? | Sizing vs auth |
|------|------------|----------------------|------------------------|---------------|------|------------|--------|----------------|
| **A** REST 500, hint `current`=250, `hint_only`, `observed_rest`=500 on session PA | **Yes** — hint ingest + session projection | S3 if `long_state` active or obs 500 | **250** | Hedge open if S3 + qty>0 + lifecycle | If allowed + enforcement + armed | P1HFG qty from **lifecycle/accounting/calculator**, not necessarily 250 | **If gate passes** | **INSUFFICIENT_EVIDENCE** that hedge qty equals coordinator 250 vs SM 500 — separate code paths |
| **B** REST 500, hint `current`=0 + `CONFIRMED_FLAT` on leg, `observed_rest`=500 still on PA | **Yes** if session retains REST fields on projection | SM: obs 500 → likely **S3** not flat | **0** long | S3 allows hedge if coord long_q>0 **fails**; cleanup rules if long≤0 | Often **denied** for hedge open | SM/coordinator **diverge** | Unlikely hedge open | Coordinator blocks qty-gated actions |
| **C** REST 0, hint `current`=500, `hint_only` | **Yes** after REST flat reconcile + hint | SM: obs 0 → **S9**/exit paths if asymmetric | **500** | DL007/remainder if states match coord | Mixed | Reconcile blockers may apply | **Structurally possible** if enforcement off + armed | SM says flat, coord says size — **structural risk** |
| **D** REST read fail, retained prev bundle, legs `STALE`/`READ_FAILED` | **Yes** — `rest_apply._failed_bundle(retain_prev)` | From stale PA + lifecycle | Coordinator may still read `current_*` if freshness hint_only on session | Most `_WRITE_ACTIONS` **blocked** via `_authority_blocks_writes` | **authorized: False** (`*_authority_STALE`) | No coordinator-approved writes | **No** (gate) | N/A |
| **E** Post-fill accounting ≠ REST-confirmed snap | **Yes** — `economics_action_blocked` / mismatch flags | SM from PA qty fields | Coordinator qty may follow PA/accounting per rules | **DYNAMIC_BE**, **DL007**, **INITIAL_LONG_TP_*** economics actions | **blocked** if `canonical_accounting_economics_blocked` | post_fill reconcile loops (M2.2) | Writes for economics actions **blocked** when blocked | Accounting gate separate from SM |

**Classification:** A/C = **confirmed structural divergence** (different fields). B = **confirmed** divergent gating SM vs coordinator. D = **confirmed** safety block. E = **confirmed** economics block family. Exact order sizes per scenario: **insufficient evidence** without live trace.

---

## Task 5 — Pending intent lifecycle

**Schema:** `p3_pending_intent_v1` (`normalize_pending_intent`). **Terminal statuses:** `completed`, `discarded`, `cleared` (`TERMINAL_PENDING_INTENT_STATUSES`). **Non-terminal:** `pending`, `acked`, `unknown` (used in code).

| Phase | Authority / function |
|-------|----------------------|
| **Create / reserve** | `stage_pending_intent_for_write` — status `pending`, `started_at`; requires enforcement on + mutate port |
| **Dispatch** | Exchange submit after `authorized: True` (orchestration) |
| **Ack** | `finalize_pending_intent_from_submit_out` → `acked` / `exchange_ack` when `ok` or conditional_confirmed |
| **Unknown** | submit_out `exchange_status_unknown` or amend unconfirmed → `unknown` |
| **Completed** | fill_confirmed, terminal_confirmed, amend_confirmed, cancel_confirmed |
| **Rejected / discarded** | failed submit / amend |
| **Fill shortcut** | `finalize_pending_intent_on_fill_confirmed`, `finalize_main_*_open_*`, `finalize_hedge_open_pending_intent_on_hedge_filled` |
| **Trade generation** | finalize checks `pi.trade_generation` vs `session_doc.trade_generation` (mismatch → no finalize) |

**Duplicate execution prevention:** (1) single non-terminal intent per session (`_assert_no_conflicting_pending`); (2) `_pending_blocks_action` on evaluate; (3) `_hedge_open_in_flight` / `_entry_submit_in_flight` business gates; (4) order ownership / link-id checks on finalize.

**No new states proposed.**

---

## Task 6 — Component boundaries

```
session_doc + open_orders
    → build_central_state_snapshot / derive_hlm_main_state  [SM-D pure]
    → evaluate_trade_coordinator                           [TM-C pure]
    → require_coordinator_write_authorization              [gate + optional pending reserve]
    → *prepare* modules (hlm_live_*_prepare_v1, conditional_prepare)  [plans/bodies]
    → HlmLiveRealExecutor / CentralOrderOperations          [REST writes]
```

| Layer | Owns |
|-------|------|
| **SM-D** | S0–S10, flat_evidence, order_substates projection |
| **TM-C** | Which actions allowed/denied, primary hint, exposure qty for gates |
| **Write authorization** | Enforcement, pending reservation, trace |
| **Preparation** | Request bodies, tick rounding, chart bindings |
| **Executor** | Transport, confirm modules, terminal polling |

**Productive exchange-write entry points (representative):** `HlmLiveRealExecutor.submit_prepared_order`, amend/cancel/trading-stop methods; P1HFG `submit_*` fns; entry session start; re-hedge/close-rest execution modules; dynamic BE authorized path.

**Coordinator requirement:** Paths above call `require_coordinator_write_authorization` when enforcement is on (grep-backed: `hlm_hedge_execution_v1`, `hlm_live_real_session_v1`, re-hedge, close-rest, partial/native amend, initial TP auth, dynamic BE auth).

**Bypass (exact evidence, existing purpose):**

| Bypass | Evidence | Purpose |
|--------|----------|---------|
| `HLM_TRADE_COORDINATOR_ENFORCEMENT≠1` | `coordinator_write_authorization.py` 66–77 | Operator DISARM / legacy pass-through (M1A) |
| Enforcement off: pending not staged | early return before `stage_pending_intent_for_write` | No durable intent when off |
| Executor `real_execution_armed` false | `real_executor.py` | Blocks exchange regardless of coordinator |
| `hedge_execution_writes_allowed()` false | P1HFG top gate | Scope gate before coordinator |
| Worker `plan_dynamic_be_exit_sync` | M1A — **no coordinator** on publish | Status projection only; **auth path** uses coordinator |

**No path modification proposed.**

---

## Task 7 — Final specification

### A. TM I/O contract

**In:** `session_doc` (required), `symbol`, `live_setup_id`, optional `accounting_*`, `open_orders`, `open_orders_snapshot_ok`, `preview`, `source_path`.  
**Out:** `main_state`, full `snapshot`, `primary_next_action`, `allowed_actions[]` (`action`, `action_id`, `reason`), `blocked_actions[]`, flags `authority_blocked`, `open_orders_book_ok`, formatted qty strings.

**Gate out:** `authorized`, `enforcement`, `action`, `action_id`, `pending_intent`, `coordinator` snapshot, `reason`.

### B. Action decision matrix
See **Task 2** table.

### C. Priority and sequencing
See **Task 3**.

### D. SM vs coordinator evidence
See **Task 4** + M2.3.

### E. Pending intent lifecycle
See **Task 5**.

### F. Decision vs execution ownership

| Decision | Owner |
|----------|--------|
| S0–S10 | SM-D |
| Action allow/deny | TM-C |
| Intent reserve | coordinator pending (enforcement on) |
| Lifecycle `hedge_state` / `tp_state` / … | P1HFG + exit modules |
| Exchange REST | Executor + order engine |
| BE plan on worker status | Worker engine (non-auth) |

### G. Can remain unchanged
- Action identifier set and `_WRITE_ACTIONS` membership.
- `evaluate_trade_coordinator` + `require_coordinator_write_authorization` split.
- Pending intent schema and conflict rules.
- Enforcement env toggle behavior.
- `coordinator_action_evidence_matrix()` documentation helper.

### H. Classified findings

| Item | Class |
|------|--------|
| `observed_rest_*` vs `current_*` under `hint_only` | **Confirmed discrepancy** (SM vs coordinator qty) |
| Enforcement default off on production DISARM | **Structural risk** (gate pass without intent) |
| Worker BE publish without coordinator | **Complementary paths** (M1A); auth path gated |
| Whether hedge order qty always matches `coordinator_exposure_qtys` | **Insufficient evidence** |
| SHORT-primary REAL end-to-end | **Insufficient evidence** |

### I. Operator decisions
1. Default **enforcement on** in REAL production vs DISARM pass-through.  
2. Align exposure qty field precedence with SM for coordinator gates or keep dual semantics.  
3. Whether worker BE publish should require coordinator (behavior change — **not** proposed here).

### J. Verification coverage

| Coverage | Scope |
|----------|--------|
| **Unit / mock** | `test_hlm_trade_coordinator_p5_enforcement_v1`, `test_hlm_final_e2e_functional_acceptance_v1`, snapshot/coordinator matrix tests |
| **Personally REAL partial** | C01–C03 tg11 traces (`HEDGE_OPEN_50`, `HEDGE_CLOSE_25`, `RE_HEDGE_50` gates in trace analysis) |
| **Frozen REAL baseline** | `0bc51292` tag (pre-V2 modular emphasis; coordinator enforcement context differs) |
| **Not verified** | Full enforcement-on REAL matrix for all 17 write actions; every PA discrepancy scenario in live exchange |

---

**STOP** — joint interface review. No implementation plan.
