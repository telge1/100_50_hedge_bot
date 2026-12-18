# HLM V2 — Phase M1A: Central architecture simplification analysis

**Date:** 2026-12-18  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **READ_ONLY_ANALYSIS** only.  
**Prior work:** [PHASE_M0_MODULAR_ARCHITECTURE_READINESS_AUDIT_20261218.md](PHASE_M0_MODULAR_ARCHITECTURE_READINESS_AUDIT_20261218.md)  
**Production / recovery reference:** tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` @ `b624027770272e868d131dd722fd29a9e4d2ddb8`

**Objective:** Simplest completion of **approved** V2 using **existing** implemented functionality — **reduced complexity and clear ownership**, not maximal use of modular **classes**.

**STOP** — joint architecture review; no implementation plan in this document.

---

## Task 1 — State machine comparison

### Implementations compared

| Symbol | Path | Role |
|--------|------|------|
| `merge_lifecycle` | `src/hlm/core/state_machine/lifecycle_merge.py` | Normalize `session_doc["hedge_lifecycle_p1hfg"]` into a lifecycle dict (defaults + allowed keys). **Read-only** on `session_doc`. |
| `build_central_state_snapshot` | `src/hlm/core/state_machine/snapshot_derive.py` | Derive S0–S10 snapshot dict (`main_state`, `order_substates`, flat evidence, hints). Calls `derive_hlm_main_state` → **uses `merge_lifecycle` internally** at multiple points. |
| `CentralStateDerivationEvaluator` | `src/hlm/core/state_machine/derive.py` | Typed wrapper: `materialize_session_document` → `collect_evidence_blockers` → **`build_central_state_snapshot`** → `CentralStateSnapshot` dataclass + observability. Exposes `merge_lifecycle` as a passthrough helper. |

Production shim: `dashboard/research_charts/hlm_central_state_snapshot_v1.py` re-exports **`build_central_state_snapshot`** and related helpers from `snapshot_derive` (no evaluator).

### Functional overlap

- **`merge_lifecycle` vs `build_central_state_snapshot`:** Not parallel authorities. `merge_lifecycle` supplies P1HFG substate fields consumed inside **`derive_hlm_main_state`** / partial-TP helpers in `snapshot_derive.py` (e.g. `partial_tp_accounting_complete` calls `merge_lifecycle` at line 214). `build_central_state_snapshot` is the **S0–S10 packaging** layer on top of `derive_hlm_main_state`.
- **`CentralStateDerivationEvaluator` vs productive functions:** **100% delegation** of core derivation math to `build_central_state_snapshot`. No duplicate S0–S10 logic in `derive.py`.

### Unique to each

| Piece | Unique behavior |
|-------|-----------------|
| `merge_lifecycle` | Substate normalization only; no `main_state`. |
| `build_central_state_snapshot` | Authoritative **main_state** + substates + flat evidence; used directly by `evaluate_trade_coordinator` (coordinator_evaluate.py:332–334). |
| `CentralStateDerivationEvaluator` | (1) `StateDerivationRequest` + **`evidence_guards`** (`evidence_guards.py`) — reconciliation / PA / accounting **overlay blockers** not applied when production calls `build_central_state_snapshot` alone; (2) `CentralStateSnapshot` typing; (3) component logging. |

### Responsibilities (approved split)

| Concern | Owner on production | Notes |
|---------|---------------------|-------|
| **State derivation (read)** | `build_central_state_snapshot` + `merge_lifecycle` | Single math body in `snapshot_derive.py`. |
| **State mutation (write)** | Legacy P1HFG / worker / persist paths writing `hedge_lifecycle_p1hfg`, accounting, flags; **`apply_central_state_snapshot_dual_write`** writes derived `hlm_main_state` / `hlm_order_substates` onto session (`snapshot_derive.py` ~759–772). | Evaluator **does not** persist. |
| **Persistence** | `hlm_live_real_store_v1` → `persistence/real_session_store.py` | Outside state machine module. |
| **Safety invariants** | Position authority blocks inside **coordinator** (`_authority_blocks_writes`); flat/S10 rules inside **snapshot_derive**; evidence guards only if evaluator harness inputs provided. | Production coordinator does **not** use `collect_evidence_blockers` today. |

### Conclusion (Task 1)

**Yes:** `build_central_state_snapshot` + `merge_lifecycle` can remain the **final V2 state derivation authority** without adding `CentralStateDerivationEvaluator` as a runtime layer. The evaluator is a **harness/typing/logging wrapper** around the same functions. Optional future: fold **evidence_guard inputs** into coordinator or dual-write sites if those blockers are desired in production — that is a **policy injection**, not a new derivation body.

**Source anchors**

```726:743:src/hlm/core/state_machine/snapshot_derive.py
def build_central_state_snapshot(
    session_doc: dict[str, Any] | None,
    *,
    open_orders: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    derived = derive_hlm_main_state(session_doc, open_orders=open_orders)
    ...
```

```28:34:src/hlm/core/state_machine/derive.py
    def derive(self, request: StateDerivationRequest) -> CentralStateDerivationOutcome:
        from .snapshot_derive import build_central_state_snapshot
        ...
        raw = build_central_state_snapshot(doc, open_orders=request.open_orders)
```

```318:334:src/hlm/core/trading_manager/coordinator_evaluate.py
def evaluate_trade_coordinator(...) -> dict[str, Any]:
    lifecycle = merge_lifecycle(session_doc)
    snap = build_central_state_snapshot(session_doc, open_orders=open_orders)
    main_state = snap["main_state"]
```

---

## Task 2 — Trading manager comparison

### Implementations compared

| Symbol | Path |
|--------|------|
| `evaluate_trade_coordinator` | `src/hlm/core/trading_manager/coordinator_evaluate.py` (canonical body); `hlm_trade_coordinator_v1.py` shim adds trace hook |
| `CentralTradingManagerEvaluator.decide` | `src/hlm/core/trading_manager/decide.py` |
| Productive write gate | `require_coordinator_write_authorization` in `coordinator_write_authorization.py` → calls **`evaluate_trade_coordinator`**, stages pending intent |

### Business logic overlap

- **`decide` delegates entirely** to `evaluate_trade_coordinator` for allowed/blocked actions and `primary_next_action` (`decide.py` 78–91).
- **No independent decision rules** in the evaluator class beyond:
  - Early **WAIT** if `TradingDecisionRequest.state_view.decision_evidence_ready` is false (production does **not** construct this view today).
  - Mapping coordinator **dict** → **`TradingActionIntent`** list with **`logical_operation_key`** dedupe vs `prior_operation_keys`.
  - Sets `execution_authorization_eligible=False` on outcomes (authorization remains **separate** gate).

### Supported actions (coordinator)

Declared in `coordinator_evaluate.py` (`ACTION_*` constants ~64–101):  
`MAIN_LONG_OPEN`, `MAIN_SHORT_OPEN`, `HEDGE_OPEN_50`, `HEDGE_CLOSE_25`, `RE_HEDGE_50`, `HEDGE_CLOSE_REST`, native amends, `DYNAMIC_BE_EXIT_SYNC`, `INITIAL_LONG_TP_*`, cleanup, `DL007_SHORT_REMAINDER`, etc.

**Evaluator intents:** Same action strings — only those returned in `allowed_actions` from the coordinator.

### Decision I/O

| | `evaluate_trade_coordinator` | `CentralTradingManagerEvaluator.decide` |
|--|------------------------------|----------------------------------------|
| **Inputs** | `session_doc`, symbol, setup id, accounting qtys, `open_orders`, preview, `source_path` | Above via `TradingDecisionRequest` + `CentralTradingStateView` + `DirectionProfile` |
| **Outputs** | Dict: `main_state`, `primary_next_action`, `allowed_actions`, `blocked_actions`, reasons | `TradingDecisionOutcome` + typed intents + operation keys |
| **Writes** | None | None |

### Authorization

- **Not inside** `evaluate_trade_coordinator` alone for exchange submits: productive path uses **`require_coordinator_write_authorization`** (enforcement on/off via env) which re-runs coordinator for a **specific action** and may **stage pending_intent** (`coordinator_pending_intent.py`).
- **`decide` does not authorize exchange writes.**

### Equivalence

- For the same session/accounting/open_orders/preview, **primary action and allowed set match** modulo:
  - Evaluator pre-gate when `decision_evidence_ready` is false (coordinator may still run if called directly).
  - Intent list filtering by `prior_operation_keys` (harness dedupe; productive gate uses pending-intent semantics instead).

**Do not run both as independent decision authorities** — approved pattern is already **single coordinator function**; evaluator is an optional **adapter**.

### Conclusion (Task 2)

**Yes:** `evaluate_trade_coordinator` (with existing **`require_coordinator_write_authorization`**) is the **final V2 trading decision authority**. `CentralTradingManagerEvaluator` is **not required** for production simplification; it adds typing and intent keys for **harness/tests**.

---

## Task 3 — Execution pipeline comparison

### Productive path (summary)

Typical hedge / exit submit (e.g. hedge open):

`hlm_live_real_worker_bridge_v1` → `process_p1hfg_tick` → `hlm_hedge_execution_v1` → `_coordinator_exchange_gate` / `_coordinator_finalize_submit` → **`HlmLiveRealExecutor`** (`hlm_live_real_execution_v1` → `execution/real_executor.py`) plus per-action confirm modules (`order_confirm/*`), safety shims, position authority, post-fill reconcile, session persist.

**Orchestration is distributed** across many `hlm_live_*` / `hlm_hedge_*` modules per action family.

### `IntegratedTradingExecutionPipeline.run_tick`

```98:123:src/hlm/execution/integrated_trading_pipeline.py
    def run_tick(...):
        ...
        decision = self.trading_manager.decide(TradingDecisionRequest(...))
        ...
        for intent in decision.intents:
            enrichment = enrich_intent(...)
            ...
            result, kind, skip = self._dispatch_intent(...)
```

Docstring: **fake-exchange harness**; uses `CentralExecutionPort`, not `HlmLiveRealExecutor` directly.

### Overlap and gaps

| Concern | Productive path | Pipeline |
|---------|-----------------|----------|
| Decision | Per-submit **`require_coordinator_write_authorization`** + selective `evaluate_trade_coordinator` calls | Batch **`decide()`** for all allowed intents |
| Calculator / qty | Inside each live module | **`enrich_intent`** / `trading_calculator_enrich.py` |
| Safety | Legacy gates + shims | `CentralSafetyPolicy` + credential factory |
| Exchange I/O | Executor + confirms + native amend modules | `CentralExecutionPort` |
| Session persist | After each submit path | Harness binding |
| Order-map / chart | `hlm_live_real_chart_*`, preview sync | Optional chart sync when pipeline attached (production: **`pipeline=None`**) |
| Ambiguous ack | Executor / pending intent / terminal polling | `pending_ambiguous_operation_keys` on pipeline instance |

### Conclusion (Task 3)

Integrating the pipeline **on the worker tick** would **add a layer** atop existing per-action modules unless those modules are **retired in the same cutover**. The pipeline **does not replace** production orchestration today; it **consolidates** harness behavior already proven in Phase 3e **dev** tests. It is **not** the simplest path to completion.

---

## Task 4 — LONG-primary lifecycle (productive vs “intended modular”)

**Productive path** = preserved production source (recovery archive bytes).  
**Intended modular hot path** (approved phase docs) = **`IsolatedPrivateWsRestWorkerHarness` → `IntegratedCentralStateComposer` / SM-E → `IntegratedTradingExecutionPipeline.run_tick` / TM-T** — **not imported from dashboard** (B1 audit).

For each step: **P** = productive, **M** = modular harness (where it exists).

| # | Step | Input authority | State derivation | Trading decision | Prep | Execution | Confirmation | Persistence | Chart / Trading Box |
|---|------|-----------------|------------------|------------------|------|-----------|--------------|-------------|---------------------|
| 1 | Primary entry | **P:** Preview + operator (`live_prepare`, entry prepare modules) | **P:** None at prepare | **P:** None at prepare | **P:** `hlm_live_entry_preparation_v1`, `hlm_live_conditional_prepare_v1`, `strategy/entry` | **P:** Executor create via live service | **P:** `order_confirm/entry_create` | **P:** Preview/session fields | **P:** Legacy preview lines; **V2 flag:** trading_box_v2 compose |
| 2 | Entry fill confirmation | **P:** WS fills → worker bridge | **P:** **SM-D** on later coordinator/dual-write | **P:** TM-C pending intent finalize (`hlm_live_pending_entry_v1`) | — | — | **P:** WS + entry terminal reconcile (`reconciliation/entry_terminal_*`) | **P:** Session + ledger | **P:** Chart sync modules |
| 3 | Hedge Open 50% | **P:** P1HFG + snapshot | **P:** **SM-D** inside coordinator | **P:** **TM-C** gate (`hlm_hedge_execution_v1` ~85–114) | **P:** P1HFG + `strategy/hedge` | **P:** Hedge execution → executor | **P:** `order_confirm/hedge_create` | **P:** Session lifecycle fields | **P:** Preview/action_lines |
| 4 | Hedge fill confirmation | **P:** WS / REST | **P:** Lifecycle fields updated in P1HFG writers | **P:** None at ingest | — | — | **P:** Fill merge + lifecycle | **P:** Session | **P:** Chart overlays |
| 5 | Partial TP creation | **P:** P1HFG + bind modules | **P:** **SM-D** partial_tp_* helpers | **P:** TM-C on amend/submit | **P:** `strategy/partial_tp` | **P:** Native amend / submit modules | — | **P:** Session | **P:** Overlay delivery (C01 trace) |
| 6 | Partial TP fill | **P:** Exchange events | **P:** **SM-D** `partial_tp_fill_confirmed` | **P:** TM-C as needed | — | — | **P:** Terminal + ledger | **P:** Session | **P:** Chart |
| 7 | Close Rest & Re-Hedge mgmt | **P:** Coordination modules | **P:** **SM-D** + `merge_lifecycle` | **P:** **TM-C** (`hlm_live_exit_order_coordination_v1`, rehedge modules) | **P:** `strategy/close_rest`, `strategy/rehedge` | **P:** Per-module executor | — | **P:** Session | **P:** Chart |
| 8 | Close Rest fill branch | **P:** Fills | **P:** Lifecycle TERMINAL_CLOSE_REST | **P:** TM-C | **P:** close_rest execution | **P:** Confirms | **P:** Session | **P:** Chart |
| 9 | Re-Hedge fill branch | **P:** Fills | **P:** `rehedge_exchange_fill_confirmed` (SM-D) | **P:** TM-C | **P:** Rehedge execution | **P:** Confirms | **P:** Session | **P:** Chart |
| 10 | Dynamic BE exit | **P:** Accounting publish (`hlm_worker_engine_v1`) **and** auth path `hlm_live_real_dynamic_be_authorization_v1` | **P:** SM-D when coordinator runs | **P:** **TM-C** on auth path only; worker publish **without** coordinator | **P:** `strategy/break_even` | **P:** Executor trading-stop path | **P:** Terminal polling | **P:** Session | **P:** Status / chart |
| 11 | Confirmed terminal / S10 | **P:** Flat evidence + closure modules | **P:** **SM-D** `evaluate_s10_completed_eligibility` | **P:** **TM-C** `hlm_live_full_trade_closure_v1` | — | **P:** Cancels / cleanup actions | **P:** REST/terminal | **P:** Session | **P:** Chart cleanup |

**Modular harness (M)** for the same steps: single **`run_tick`** would attempt to batch intents; **not production-verified**; SHORT close-rest create blocked in enrich (Phase 3e.2 doc).

### Functional differences / unknowns

- **Dynamic BE:** dual entry (worker publish vs coordinator auth) — **not unified** under one decision call in production.
- **Initial Long TP** actions exist in coordinator; productive wiring is **authorization modules**, not full pipeline tick.
- **Chart:** V2 bridge adds **read/compose** paths; legacy still **writes** `action_lines` / `order_map` for many flows.
- **M path unknowns:** Parity of executor edge cases (native amend uncertainty, coordinator enforcement off, multi-cycle keys) vs distributed modules — **dev tests only**.

*(Manual external closure excluded per assignment.)*

---

## Task 5 — Architecture alternatives

### A — Productive V2 **functions** as final authorities; trim legacy orchestration incrementally

| Dimension | Assessment |
|-----------|------------|
| **Integration changes** | Direct imports of `hlm.core.*` already widespread; continue **retiring shim files** and collapsing duplicate orchestration **per LEG row** ([LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md)); optional: inject evidence guards at coordinator/dual-write **without** evaluator class. |
| **Legacy becoming unnecessary** | Duplicate facades (`hlm_central_state_snapshot_v1` re-export only), duplicate coordinator entry points, file-path fallbacks called out in LEG-025, extra shadow-only paths when enforcement stable. |
| **Compatibility** | Keep `PYTHONPATH` + bridge filenames until cutover commits; preserve pending-intent and executor contracts. |
| **New layers** | **None** if evaluator/pipeline stay harness-only. |
| **Complexity** | **Reduces** call graph depth; one derivation function, one coordinator function. |
| **Safety** | Preserves production gates; risk is **premature shim removal** without regression — mitigated by checkpoints. |
| **Verification** | Strong: REAL partial + frozen baseline; modular unit tests on bodies. |
| **Gaps** | Per-action orchestration remains until each LEG retirement; evidence_guards not in production unless explicitly added. |
| **Migration risks** | Shim removal regressions; prod/dev byte drift (11 `hlm_*` modules, 1 `src/hlm` file). |

### B — Integrate typed evaluator classes + `IntegratedTradingExecutionPipeline` as **replacements**

| Dimension | Assessment |
|-----------|------------|
| **Integration changes** | Worker tick must build `CentralTradingStateView`, attach pipeline, route **all** submits through `_dispatch_intent`; retire or bypass `hlm_hedge_execution_v1` chains. |
| **Legacy unnecessary** | Theoretically many `hlm_live_*` submitters — **after** proven parity. |
| **Compatibility** | Must keep pending-intent, native amend, order-map, chart until parity proven. |
| **New layers** | **Yes** — view composer + pipeline batch tick **above** existing modules during transition. |
| **Complexity** | **Increases** short-term; may decrease only after **full** retirement of distributed orchestration. |
| **Safety** | Risk of bypassing action-specific confirms/gates embedded in live modules. |
| **Verification** | Phase 3e harness + unit tests; **missing** production REAL parity for full tick. |
| **Gaps** | SHORT close-rest auto-create; uncertain amend; dynamic BE dual path. |
| **Migration risks** | High blast radius single tick; difficult bisect on REAL regressions. |

### C — Retain selected facades **only where demonstrable value**

| Dimension | Assessment |
|-----------|------------|
| **Keep** | `evaluate_trade_coordinator`, `build_central_state_snapshot`, `merge_lifecycle`, `HlmLiveRealExecutor`, strategy calculators, safety/PA modules, **optional** `CentralTradingStateView` in tests only. |
| **Demote to harness/test** | `CentralStateDerivationEvaluator`, `CentralTradingManagerEvaluator`, `IntegratedTradingExecutionPipeline` (already documented as harness). |
| **Retain optionally** | Chart `dashboard_api_bridge` (flag-gated value proven); observability wrappers. |
| **Complexity** | **Lowest** — aligns code with **actual** production authority map. |
| **Verification** | Matches M0 evidence; no new claims. |

---

## Task 6 — Recommendation

### Simplest evidence-supported architecture

Adopt **Alternative A + C** (same substance): treat **already-productive modular functions** as the completed V2 core; **do not** require integrating evaluator classes or the integrated pipeline for “V2 completeness.”

### Single authorities (recommended)

| Role | Authority |
|------|-----------|
| **State derivation** | `merge_lifecycle` + `build_central_state_snapshot` (`src/hlm/core/state_machine/`) |
| **Trading decision** | `evaluate_trade_coordinator` + **`require_coordinator_write_authorization`** for writes (`src/hlm/core/trading_manager/`) |
| **Execution orchestration** | Existing **distributed** productive modules (`hlm_hedge_execution_v1`, `hlm_live_*` execution family) coordinating **`HlmLiveRealExecutor`** — **not** `IntegratedTradingExecutionPipeline.run_tick` |
| **Exchange writes** | **`HlmLiveRealExecutor`** through safety shims (`safety/*`, `exchange_write_guard`, ownership) |
| **Session persistence** | `persistence/real_session_store.py` via `hlm_live_real_store_v1` shim |

### Unresolved data ownership (operator decisions)

1. Whether **evidence_guards** (`StateDerivationRequest` overlays) become production policy or remain harness-only.
2. **Dynamic BE** single decision entry (worker publish vs coordinator auth).
3. **Chart writer** default: legacy `action_lines` vs V2 writer suppression scope.
4. **SHORT-primary REAL** acceptance before treating coordinator parity as complete.
5. **Prod/dev byte alignment** for 11 differing `hlm_*` modules and `flat_position_lifecycle.py`.

### Remain unchanged (evidence-based)

- `src/hlm/strategy/*` calculators and bridges.
- `evaluate_trade_coordinator` body and coordinator enforcement/pending-intent machinery.
- `HlmLiveRealExecutor` and order-confirm modules.
- Frozen baseline reference tag policy (personally verified REAL baseline).

### May become unnecessary after **verified** migration (not now)

- `CentralStateDerivationEvaluator` / `CentralTradingManagerEvaluator` as **runtime** entry points (retain for tests/harness).
- `IntegratedTradingExecutionPipeline` as a **production** tick (retain for Phase 3e regression).
- Import-only shims (`hlm_central_state_snapshot_v1`, parts of `hlm_trade_coordinator_v1`) once callers import `hlm.core` directly.
- Redundant coordinator call sites if consolidated **without** changing outcomes (requires proof).

### Operator approvals required before any implementation

1. Confirm **function-first** V2 completion definition (reject mandatory pipeline cutover).
2. Approve **LEG-by-LEG** retirement order vs frozen production bytes.
3. Resolve **dynamic BE** and **chart ownership** policies (M0 §G).
4. Approve scope of **REAL** regression required per retirement tranche.

### Smallest independently verifiable integration boundary (unchanged from M0)

**Chart API read-path / `trading_box_v2`** under existing dashboard integration flag — does not move decision or execution authority.

**Explicitly not smallest:** full `run_tick` production cutover.

---

## References

- B1 call chains: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218/HLM_V2_B1_ACTUAL_CALL_CHAINS.md`
- Agent 2 audit: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_AGENT2_ARCHITECTURE_AUDIT_20261218/AUDIT_REPORT.md`
- Trading manager ownership: [TRADING_MANAGER_INTERFACE_OWNERSHIP.md](TRADING_MANAGER_INTERFACE_OWNERSHIP.md)

**END — STOP for joint architecture review.**