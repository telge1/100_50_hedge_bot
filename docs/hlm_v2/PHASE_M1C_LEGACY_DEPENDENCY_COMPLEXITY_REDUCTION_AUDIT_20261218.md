# HLM V2 — Phase M1C: Legacy dependency and complexity reduction audit

**Date:** 2026-12-18  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **READ_ONLY_ANALYSIS** only.  
**References:** [M0](PHASE_M0_MODULAR_ARCHITECTURE_READINESS_AUDIT_20261218.md), [M1A](PHASE_M1A_CENTRAL_ARCHITECTURE_SIMPLIFICATION_ANALYSIS_20261218.md), [M1B](PHASE_M1B_DATA_OWNERSHIP_MUTATION_AUTHORITY_ANALYSIS_20261218.md)  
**Production authority:** recovery tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` @ `b6240277`

**Premise (from prior audits):** No competing authoritative state machines, trading managers, exchange writers, or incompatible data owners were established. This audit maps **remaining hybrid complexity** and **evidence-backed** retirement potential — not invented defects.

**STOP** — joint architecture review; no implementation plan.

---

## Task 1 — Legacy responsibility inventory

**Sources:** [LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md), [MIGRATION_MAP.md](MIGRATION_MAP.md), production tree @ recovery bytes, Agent 2 `metrics.json` (import universe).

### Scope counts (1038-path production manifest)

| Scope | Files | Lines (prod) |
|-------|------:|-------------:|
| `dashboard/research_charts/hlm_*.py` | **274** | **58,520** |
| `src/hlm/**/*.py` | **248** | **33,092** |
| Frozen V1 REAL baseline `0bc51292` (`hlm_*.py` only) | **229** | **50,617** |
| `src/hlm` at `0bc51292` | **0** | **0** |

### Inventory table (LEG + productive orchestration)

Each row: primary **classification** (sub-responsibilities may differ). **LOC** = production line count. **Callers** summarized from LEG + B1 chains + grep seeds (`api.py`, `hlm_autonomous_worker_v1`, `hlm_live_real_worker_bridge_v1`, `hlm_hedge_execution_v1`).

| ID / module | LOC | Productive responsibility | Modular replacement | Classification |
|-------------|-----|----------------------------|---------------------|----------------|
| **LEG-002** `hlm_central_state_snapshot_v1.py` | 83 | Re-export `build_central_state_snapshot`, dual-write | `core/state_machine/snapshot_derive.py` | **REQUIRED_COMPATIBILITY_BRIDGE** |
| **LEG-005** `hlm_trade_coordinator_v1.py` | 175 | Ports + trace wrapper around coordinator | `core/trading_manager/*` | **REQUIRED_COMPATIBILITY_BRIDGE** + **REQUIRED_SAFETY_MECHANISM** (enforcement wiring) |
| **LEG-007** `hlm_live_real_store_v1.py` | ~100 | Persist entry shim | `persistence/real_session_store.py` | **REQUIRED_COMPATIBILITY_BRIDGE** |
| **LEG-006** `hlm_live_*_confirm_v1.py` (family) | 9–19 each | Post-ack confirm re-exports | `execution/order_confirm/*` | **REQUIRED_COMPATIBILITY_BRIDGE** |
| **LEG-025** safety/ownership shims (`hlm_exchange_write_guard_v1`, etc.) | 5–24 | REAL gate re-exports | `safety/*`, `execution/order_ownership.py` | **REQUIRED_SAFETY_MECHANISM** + **REQUIRED_COMPATIBILITY_BRIDGE** |
| **LEG-010–018** strategy bridges (`hlm_hedge_targets_v1`, qty/prepare) | 72–703 | Re-exports + local snapshot helpers | `strategy/*` | **MODULAR_REPLACEMENT_AVAILABLE** (math) + **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** (local helpers) |
| **LEG-026–027** PA / reconcile shims | 35–59 | Re-export reconciliation bodies | `reconciliation/*`, `positions/*` | **REQUIRED_COMPATIBILITY_BRIDGE** (worker also **direct** `hlm.reconciliation.*`) |
| **LEG-028** `hlm_setup_ledger_v1.py` | large | Accounting replay bridge | `accounting/*` | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** + **extracted_bridge** |
| **LEG-029** worker ledger persist | in `hlm_worker_engine_v1` | Fill files + dedupe | `persistence/*` (3c.2 harness) | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** |
| **LEG-030–032** chart/preview | 1005+ sync | `action_lines`, chart sync, opt V2 lifecycle | `chart/*`, `preview/service.py` | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** + **callers_migrating** |
| **LEG-019–024** exchange WS/REST | various | Transport + bundle (prod mixed) | `exchange/bybit/*` | **REQUIRED_SHARED_INFRASTRUCTURE** + **NOT_PROVEN** prod REST cutover |
| `hlm_hedge_execution_v1.py` | **1269** | P1HFG tick orchestration, coordinator gates, submits | None single module — calls executor + live helpers | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** |
| `hlm_live_real_worker_bridge_v1.py` | **1482** | REAL worker tick, BE auth, persist ordering | — | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** |
| `hlm_live_real_session_v1.py` | **2057** | REAL START, session lifecycle | `persistence` + modular confirms | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** |
| `hlm_worker_engine_v1.py` | **1496** | Worker accounting, status publish, fills | `accounting` body partially | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** |
| `hlm_execution_trace_v1.py` | **1752** | Trace pipeline | observability policy | **REQUIRED_SHARED_INFRASTRUCTURE** |
| `hlm_autonomous_worker_v1.py` | **1074** | Process entry, WS wake, tick loop | partial direct `hlm.*` | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC** |
| Runtime shims (`hlm_persistence_runtime_shim_v1`, `hlm_reconciliation_runtime_shim_v1`, `hlm_execution_runtime_shim_v1`) | 19–110 | Wire ports at import | port pattern | **REQUIRED_COMPATIBILITY_BRIDGE** |
| `CentralTradingManagerEvaluator` / `IntegratedTradingExecutionPipeline` | in `src/hlm` | Harness / tests | N/A on prod | **HARNESS_OR_TEST_ONLY** (no dashboard imports) |
| `hlm_exit_decisions_v1` | in 166-SCC | Exit planning helpers in legacy cycle | partial `hlm_exit_sync_v1` | **REQUIRED_PRODUCTIVE_BUSINESS_LOGIC**; second coordinator authority **NOT_PROVEN** (Agent 2) |

**Thin bridges:** **44** `hlm_*.py` files &lt;120 lines with `from hlm.` imports — overwhelmingly **REQUIRED_COMPATIBILITY_BRIDGE** / **MODULAR_REPLACEMENT_AVAILABLE** at import path only; **not** automatic **RETIREMENT_CANDIDATE** until caller sweep per LEG prerequisites.

**Verification evidence (cross-cutting):** Phase 1b–5b checkpoints; `tests/hlm_v2/*` (132 files); mandatory legacy gates per LEG rows; REAL baseline `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` @ `0bc51292`; partial C01–C03 trace; Agent 2 import metrics.

---

## Task 2 — Import dependency analysis

**Evidence:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_AGENT2_ARCHITECTURE_AUDIT_20261218/metrics.json` (production seed closure).

| Graph | Result |
|-------|--------|
| `src/hlm` modules **reached from HLM seeds** | **0** import cycles (Agent 2 + architecture tests) |
| Legacy `research_charts.hlm_*` | **Strongly connected component: 166 modules** (executor, exit, worker, autonomous, hedge_service, live_mock*, close_rest*, partial_tp*, etc.) |
| Smaller SCC | **2 modules:** `hlm_live_notional_phase_v1` ↔ `hlm_live_preflight_v1` |
| Additional SCC | **4 modules** (research/pool-adjacent; third SCC in metrics) |
| Reached LOC | legacy HLM **~56,602** / 249 files; `src/hlm` **~25,760** / 177 reached |

**Productive runtime dependency:** Trading tick closure is dominated by the **166-module legacy SCC** (`hlm_autonomous_worker_v1` → … → `hlm_hedge_execution_v1` → executor shims). **`src/hlm` is imported through thin bridges and direct imports** (WS normalize, PA, flat lifecycle, coordinator body) — acyclic internally.

**Type-only / conditional:** Widespread `try/except ImportError` and lazy imports inside functions (e.g. dual-write, chart adapters) — reduce **import-time** edges but **not** runtime coupling.

**Compatibility-induced edges:** `hlm_*_v1` bridges → `hlm.*`; runtime shims register ports → dashboard callbacks.

**Unnecessary dependencies (evidence-backed):** **INSUFFICIENT_EVIDENCE** to mark individual import edges removable without caller migration plans. **`hlm_exit_decisions_v1` in SCC** is **STRUCTURAL_RISK_ONLY** as second decision authority (not proven).

**Reduction without new components:** Yes — **incremental** edge removal by (1) replacing `from .hlm_foo_v1` with `from hlm...` at stable boundaries, (2) retiring re-export-only files after byte-deploy. That **shrinks the SCC** over time; it does not require evaluators or pipeline.

---

## Task 3 — Redundant `apply_central_state_snapshot_dual_write`

**Definition:** `snapshot_derive.apply_central_state_snapshot_dual_write` — mutates `session_doc` fields `hlm_main_state`, `hlm_order_substates`, pending_intent normalize, snapshot meta (derived from current `session_doc`).

### Productive callers (excluding backups/tests)

| Caller | Role | Frequency |
|--------|------|-----------|
| `real_session_store._save_real_session_locked` | **Always** on every `save_real_session` / `mutate_real_session` | **Every persist** |
| `hlm_hedge_execution_v1.py` | After lifecycle milestones | **3** call sites (~797, ~946, ~1074) |
| `hlm_hedge_open_cancel_v1.py` | Post-cancel S10 path | **1** |
| `flat_position_lifecycle.py` | Flat reconcile session finalize | **1** |
| Port indirection | `hlm_persistence_runtime_shim_v1`, `hlm_reconciliation_runtime_shim_v1` | Registers impl for above |

### Ordering and inputs

Typical hedge path: **`persist_lifecycle(session_doc, lifecycle)`** (or exit coordination) **then** `apply_central_state_snapshot_dual_write(session_doc)` — inputs to dual-write **can differ** from pre-persist state because lifecycle subtree changed.

Worker bridge then **`persist_real_session_patch` / save** → dual-write runs **again** on the same in-memory doc if fields already updated.

### Correctness vs redundancy

| Question | Finding |
|----------|---------|
| Idempotent on unchanged doc? | Re-derives same snapshot if `session_doc` unchanged — **likely** idempotent for fields |
| Both calls required? | **INSUFFICIENT_EVIDENCE** for safe removal of in-tick calls without proving no consumer reads `hlm_main_state` **between** intra-tick dual-write and final persist **without** re-derive |
| Persistence ordering | Intra-tick calls update **RAM** before durable write; persist hook is **authoritative** for disk |
| Regression coverage | `test_hlm_central_state_snapshot_p3_v1.py`, `test_hlm_partial_tp_fill_close_rest_gate_v1.py`, `test_hlm_final_e2e_functional_acceptance_v1.py` exercise dual-write; **no** test proving hedge_execution’s three extras are required vs persist-only |
| Measured performance | **No** production timing evidence in repo for dual-write cost (Agent 2: structural only for other duplicate writers) |

**Classification:** **CONFIRMED_REDUNDANT_MUTATION** (in-tick + on-save) with **NECESSARY_PROJECTION** on-save; removal of extras is **RETIREMENT_CANDIDATE** after targeted regression, not proven safe today.

---

## Task 4 — Code growth analysis (comparable scope)

| Category | Evidence (≈ lines / files) |
|----------|---------------------------|
| **Modular extraction (`src/hlm`)** | **+33,092** lines, **248** files (absent at `0bc51292`) |
| **Legacy dashboard HLM growth** | **+7,903** lines (**58,520 − 50,617**), **+45** files (**274 − 229**) on same family |
| **Compatibility bridges** | **44** thin `hlm_*.py` &lt;120 lines with `hlm.` imports; many LEG `extracted_bridge` rows |
| **New trading / safety functionality** | Trace (~1752), coordinator enforcement (5b.3+), PA/reconcile modular bodies, native amend modules, clean-start/worker-gen (1177 clean_start LOC), direction support — embedded in legacy LOC growth (not separately counted without file attribution study) |
| **Duplicate business logic** | DUP table in LEG inventory: **resolved** for calculators; **open** DUP-009 terminal vs classify — **NOT_PROVEN** removable |
| **Duplicate orchestration** | Typed TM/pipeline in `src/hlm` **unused** on prod (**HARNESS**) — ~700+ LOC harness, not duplicate productive path |
| **Test / harness** | `tests/hlm_v2` 132 files (dev worktree); dashboard `tests/test_hlm_*` large — excluded from 1038 prod manifest but drives dev LOC |
| **Unrelated research charts** | Part of 166-SCC includes pool/backtest modules — coupling, not all HLM trading |

**Do not estimate removable LOC** without per-LEG caller verification. **Total hybrid reachable legacy+src_hlm** ≈ **132,902** LOC reached from seeds (Agent 2).

---

## Task 5 — Independently verifiable simplification boundaries

Ranked **low coupling first**; preserve Chart / Trading Box behavior.

| Rank | Candidate | Existing replacement | Current path | Verification required | Regression risk | Structural gain |
|------|-----------|---------------------|--------------|----------------------|-----------------|-----------------|
| **1** | Document/demo: TM-T / SM-E / pipeline unused | M1A | No prod imports | Static grep audit (done) | None | Clarifies architecture |
| **2** | Intra-tick `dual_write` in `hlm_hedge_execution_v1` (3 sites) + open_cancel + flat if persist follows | Persist hook only | Hedge tick → RAM → worker save | Extend P3/partial-TP/e2e tests; REAL scoped hedge-open/partial-TP | Stale `hlm_main_state` read mid-tick | Fewer derives per tick |
| **3** | Retire **re-export-only** bridges (&lt;50 LOC): `hlm_exchange_write_guard_v1`, confirms, `hlm_central_state_snapshot_v1` | Direct `hlm.*` imports | All REAL paths | Import sweep + mandatory gates | Import/order regressions | −SCC edges, −files |
| **4** | `hlm_trade_coordinator_v1` → direct `coordinator_evaluate` + port install at worker bootstrap | LEG-005 | Worker/hedge gates | Enforcement + pending-intent REAL tests | Coordinator trace/regression | One less shim |
| **5** | Coordinator **read** deduplication (gate + BE pre-check) | Same function | Multiple `evaluate_trade_coordinator` calls | Performance/trace only unless behavior change | Low if read-only | CPU only — **NOT_PROVEN** value |
| **6** | Chart V2: read-only trading_box (already flag) | `dashboard_api_bridge` | API | Browser + HTTP golden | Presentation only | No ownership change |
| **7** | Full pipeline / evaluator integration | — | Harness only | **Rejected** for simplification per M1A | High | **Increases** complexity |

**Recovery scope for each:** rollback to tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` + local backup; per-LEG checkpoints in inventory.

---

## Task 6 — Final report

### A. Complete legacy responsibility inventory

Task 1 table + [LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md) LEG-001–LEG-033.

### B. Productive dependency map

- **Tick:** `app.py` → `hlm_autonomous_worker_v1` → `hlm_live_real_worker_bridge_v1` / `HlmLiveRealSession` → `hlm_hedge_execution_v1` → `hlm_live_real_execution_v1` → `HlmLiveRealExecutor`.
- **Decision/snapshot bodies:** `hlm.core.trading_manager.coordinator_evaluate`, `hlm.core.state_machine.snapshot_derive` (via bridges).
- **Persistence:** `hlm.persistence.real_session_store` (shim entry `hlm_live_real_store_v1`).
- **Import topology:** **166-module** legacy SCC + **acyclic** `src/hlm` body.

### C. Confirmed redundancy inventory

| Item | Class |
|------|-------|
| Extra `apply_central_state_snapshot_dual_write` before persist (hedge_execution ×3, open_cancel, flat lifecycle) + persist hook | **CONFIRMED_REDUNDANT_MUTATION** |
| Unused evaluator/pipeline classes on production | **HARNESS_OR_TEST_ONLY** (organizational duplicate, not runtime) |
| Repeated coordinator **read** | Redundant work; **not** write conflict |

### D. Necessary legacy functionality

- P1HFG orchestration (`hlm_hedge_execution_v1`, worker bridge, session module).
- Executor + confirm + safety shims (until port-only cutover).
- Preview/chart sync writers (LEG-030; behavior frozen).
- Worker WS transport (`hlm_worker_ws_v1` / private service) until exchange port prod cutover.
- Trace + coordinator enforcement + pending intent.

### E. Evidence-supported retirement candidates (after verified migration)

| Candidate | LEG / note |
|-----------|------------|
| Thin import bridges (44 files) | Per-LEG `retirement_pending` criteria |
| `hlm_central_state_snapshot_v1` filename | LEG-002 when imports direct |
| Extra dual-write call sites | M1B F3 — after tests |
| Shim filenames for flat/entry/post-fill where worker already direct | LEG-033, LEG-027 |
| Harness-only typed TM/SM-E/pipeline docs marked non-runtime | M1A — no file delete required for simplification |

**Not retirement candidates without proof:** `hlm_hedge_execution_v1`, `hlm_live_real_worker_bridge_v1`, `hlm_worker_engine_v1`, `hlm_exit_decisions_v1` (orchestration).

### F. Code growth explanation

See Task 4: **primary growth = new `src/hlm` package (+33k LOC)** + **moderate legacy HLM (+8k LOC, +45 files)** since `0bc51292`; bridges + safety + trace + REAL features drive legacy portion; **not** a second copy of coordinator/SM math on production.

### G. Ranked simplification boundaries

Task 5 table (ranks 1–7).

### H. Architectural decisions (operator)

1. Approve **function-first completion** vs mandatory pipeline (M1A).
2. Approve **dual-write deduplication** experiment scope (which call sites).
3. Approve **LEG-by-LEG** bridge retirement order vs production byte stability.
4. **166-SCC reduction** goal: import hygiene only vs orchestration consolidation (latter is high risk).
5. Exchange/port cutover (LEG-019–024) timeline — affects dependency graph, not short-term LOC.

### I. Meaningful simplification vs reorganization

| Approach | Verdict |
|----------|---------|
| **Retire compatibility bridges + direct `hlm` imports** | **Meaningful** — fewer files, smaller SCC, clearer ownership; **same** runtime behavior if done correctly |
| **Remove redundant dual-write** | **Meaningful** minor — less CPU and mutation churn; behavior must stay identical |
| **Integrate evaluators/pipeline on prod** | **Reorganization + added layer** — not simplification (M1A) |
| **Move formulas already in `src/hlm`** | **Mostly done** — further moves are **import path** changes, modest gain |
| **Splitting orchestration modules without merging paths** | **Not simplification** — file churn only |

**Bottom line:** Further migration provides **meaningful** simplification only when it **retires bridges, redundant derives, and SCC edges** while keeping **productive orchestration** (`hedge_execution`, worker bridge, executor). **Formula extraction alone** is largely **complete**; remaining work is **dependency and mutation hygiene**, not a new architecture.

---

## References

- Agent 2: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_AGENT2_ARCHITECTURE_AUDIT_20261218/AUDIT_REPORT.md`
- Import metrics: `.../metrics.json`
- Dual-write implementation: `src/hlm/core/state_machine/snapshot_derive.py` (`apply_central_state_snapshot_dual_write`)

**END — STOP for joint architecture review.**