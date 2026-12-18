# HLM V2 — Phase M0: Modular architecture readiness audit (read-only)

**Date:** 2026-12-18  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **READ_ONLY_ANALYSIS** only.  
**Canonical DEV:** `feature/hlm-modular-v2-v1` @ `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`, HEAD `b6240277` (matches recovery commit).  
**Production byte authority:** `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`  
**Immutable recovery reference:** tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` @ `b624027770272e868d131dd722fd29a9e4d2ddb8`

**Functional status (unchanged):** `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — production is **hybrid**: modular `src/hlm` bodies + legacy dashboard orchestration. Partial REAL verification only (C01–C03 checkpoint).

**STOP** — await joint architecture review and operator decisions. No implementation authorized by this document.

---

## Task 1 — Recovery follow-up (read-only)

### Hygiene allowlist change in `b6240277`

**File:** `hedge_line_manager_v1/tools/hlm_repository_hygiene_staged_v1.py`

**Change:** Adds `RECOVERY_RUNTIME_ARCHIVE_PREFIXES` for exactly one path prefix:

`hedge_line_manager_v1/reports/recovery_archives/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/recovery_runtime_20261218/source/`

and raises staged blob limit to `MAX_RECOVERY_RUNTIME_ARCHIVE_BYTES` (1 MiB) **only** under that prefix.

**Scope assessment:** Does **not** widen limits for normal `dashboard/` paths, checkpoints, or unrelated trees. Secret patterns, forbidden suffixes, and session JSON allowlists are unchanged. Unrelated repository protections remain at `MAX_STAGED_BYTES` (262 KiB) except known large dashboard JS at repo root paths in `KNOWN_LARGE_DASHBOARD_JS`.

**Prior override note:** `HLM_CANONICAL_DEVELOPMENT_OVERRIDE=1` during earlier preservation was from the **agent shell environment** (stale A5 recovery session), not from repository config. Phase 7 commit used **no** override; pre-commit passed.

### Permission metadata (three reported mode differences)

Archive `metadata/file_modes.tsv` vs **production disk** (not git-archive extract):

| Path | Archived mode | Production | Status |
|------|---------------|------------|--------|
| `src/hlm/core/state_machine/snapshot_derive.py` | 0o644 | 644 | OK |
| `src/hlm/core/trading_manager/coordinator_evaluate.py` | 0o644 | 644 | OK |
| `src/hlm/core/trading_manager/coordinator_pending_intent.py` | 0o644 | 644 | OK |

**Remaining recovery verification limitations**

- Remote `git archive` extraction can yield `0o664` on some files (umask); restoration must apply `file_modes.tsv`.
- Checkpoint **not** globally functionally verified (C02 uncertain-amend branch; stale session after manual flat; occasional delays).
- Production ≠ single Git `HEAD`; DEV `HEAD` includes recovery docs/archive not deployed to production tree.
- Chart recovery archive on branch `recovery/hlm-v2-chart-personally-verified-20261218` is **not** an ancestor of current canonical branch — C01–C03 archive is the independent production reference.

---

## Task 2 — Approved V2 architecture (recovered from authority docs)

**Single entry:** [CANONICAL_SOURCE_AUTHORITY.md](CANONICAL_SOURCE_AUTHORITY.md), [ARCHITECTURE.md](ARCHITECTURE.md), [MIGRATION_MAP.md](MIGRATION_MAP.md).

### Approved component boundaries (summary)

| Domain | Approved owner (`src/hlm`) | Interface ownership doc |
|--------|---------------------------|-------------------------|
| Models / commands / events | `core/models`, `core/commands`, `core/events` | ARCHITECTURE index |
| State S0–S10 + lifecycle substates | `core/state_machine/` | [STATE_MACHINE_INTERFACE_OWNERSHIP.md](STATE_MACHINE_INTERFACE_OWNERSHIP.md) |
| Trade decisions (no exchange writes) | `core/trading_manager/` | [TRADING_MANAGER_INTERFACE_OWNERSHIP.md](TRADING_MANAGER_INTERFACE_OWNERSHIP.md) |
| Strategy math (F0–F4, G1, BE, close rest) | `strategy/*` | Phase 1b checkpoints |
| Exchange REST / WS | `exchange/bybit/rest`, `exchange/bybit/websocket/` | [REST_INTERFACE_OWNERSHIP.md](REST_INTERFACE_OWNERSHIP.md), [WEBSOCKET_INTERFACE_OWNERSHIP.md](WEBSOCKET_INTERFACE_OWNERSHIP.md) |
| Execution port + REAL executor | `execution/` | [EXECUTION_INTERFACE_OWNERSHIP.md](EXECUTION_INTERFACE_OWNERSHIP.md) |
| Safety / arming | `safety/` | [SAFETY_INTERFACE_OWNERSHIP.md](SAFETY_INTERFACE_OWNERSHIP.md) |
| Position authority | `positions/` | [POSITION_INTERFACE_OWNERSHIP.md](POSITION_INTERFACE_OWNERSHIP.md) |
| Reconciliation / terminals | `reconciliation/` | [RECONCILIATION_INTERFACE_OWNERSHIP.md](RECONCILIATION_INTERFACE_OWNERSHIP.md) |
| Accounting | `accounting/` | [ACCOUNTING_INTERFACE_OWNERSHIP.md](ACCOUNTING_INTERFACE_OWNERSHIP.md) |
| Persistence | `persistence/` | [PERSISTENCE_INTERFACE_OWNERSHIP.md](PERSISTENCE_INTERFACE_OWNERSHIP.md) |
| Chart / preview read-write contracts | `chart/`, `preview/` | [CHART_LINE_MANAGER_INTERFACE_OWNERSHIP.md](CHART_LINE_MANAGER_INTERFACE_OWNERSHIP.md) |
| Observability | `observability/` | [OBSERVABILITY.md](OBSERVABILITY.md) |

### Approved authority split

- **Trading decision authority:** `evaluate_trade_coordinator` body in `coordinator_evaluate.py` (approved); typed facade `CentralTradingManagerEvaluator.decide` is the **preferred API** for harness/integration phases (3e.x), decision-only.
- **State ownership:** session document + `trade_generation` on disk (`hlm_live_real_store` / `persistence/real_session_store`); S0–S10 derived via `build_central_state_snapshot` + `lifecycle_merge`.
- **Execution authority:** `HlmLiveRealExecutor` + legacy `hlm_hedge_execution_v1` / live modules with safety gates — **not** approved for wholesale replacement by `IntegratedTradingExecutionPipeline` on production until explicit cutover phases.
- **Exchange position/order authority:** REST reconcile + PA store (`positions/confirmed_runtime`) with legacy `_CONFIRMED_STORE` still authoritative on production per Phase 3b.2 acceptance.
- **Logging:** canonical trace `HLM_EXECUTION_TRACE_MODE`; modular `observability` at component boundaries (additive).

### Approved migration stages (from acceptance docs)

Phases **1** (foundation), **1b** (calculators), **1c** (observability), **2** (exchange dev accepted, production blocked), **3a–3c** (execution/safety/accounting/persistence **dev verified**), **3d** (state machine), **3e** (trading manager), **4a** (chart), **5b** (physical migration of SM/TM bodies). See `docs/hlm_v2/PHASE_*_VERIFICATION.md` and [MIGRATION_MAP.md](MIGRATION_MAP.md).

### Distinguish approved vs experimental

| Approved | Experimental / not production-cutover |
|----------|----------------------------------------|
| Bridge pattern: modular body + `dashboard/.../hlm_*_v1.py` shim | Replacing entire worker loop with `IntegratedTradingExecutionPipeline` without phase gate |
| `HLM_V2_BYBIT_REST_PORT` dev harness | Production REST port default |
| `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION` (flag-gated) | Full suppression of legacy preview writers without operator verify |
| Direction profiles in `core/direction` | Integration-branch-only experiments (read-only historical) |

Consolidation checkpoint `5f932daa` explicitly **excluded** unverified WIP and prod-only orphan modules from canonical tip narrative ([CANONICAL_SOURCE_AUTHORITY.md](CANONICAL_SOURCE_AUTHORITY.md) §2).

---

## Task 3 — Component readiness matrix

**Legend:** Classifications per assignment (no percentages).

**Production caller evidence:** static grep/read of production tree @ recovery manifest bytes; `dashboard/research_charts` has **no** imports of `CentralTradingManagerEvaluator`, `CentralStateDerivationEvaluator`, or `IntegratedTradingExecutionPipeline` (zero files). Modular functions are reached via **legacy shims** and **direct `hlm.*` imports** (160+ import lines in production `dashboard/research_charts`).

**Prod vs DEV (`src/hlm`):** **247/248** paths identical on manifest; **1 diff:** `reconciliation/flat_position_lifecycle.py`.  
**Prod vs DEV (`dashboard/research_charts/hlm_*`):** **263 match, 11 differ** (execution/service/close-rest/preview/reconciliation shim modules — not deployed from DEV tip).

### Matrix (condensed)

| Component | Primary paths | Approved responsibility | Implementation | Production callers | Tests / dev verify | REAL verify | Classification |
|-----------|---------------|----------------------|----------------|-------------------|-------------------|-------------|----------------|
| **Public market WS** | `exchange/bybit/websocket/public/`, legacy `hlm_instrument_precision_v1` | Reference prices | Modular adapters + legacy pool WS | Legacy precision / charts | Phase 2B7 | Prod uses legacy paths | **LEGACY_COMPATIBILITY_REQUIRED** |
| **Private WS lifecycle** | `websocket/private/*`, `hlm_worker_ws_v1`, `hlm_private_ws_service_v1` | Order/position events | Modular normalize + legacy transport | Worker WS stack | Phase 2B1–B4 **dev** | REAL WS on prod (legacy) | **PARTIALLY_IMPLEMENTED** |
| **Private WS normalize** | `position_events.py`, `order_events.py`, bridges | Event normalization | **COMPLETE** bodies | `hlm_worker_engine`, `hlm_autonomous_worker` direct modular imports | 2B2, architecture tests | Active | **COMPLETE_AND_RUNTIME_ACTIVE** (normalize only) |
| **REST port** | `exchange/bybit/rest/`, `hlm_v2_bybit_rest` bridges | Snapshots, history | **COMPLETE** in dev acceptance | `HLM_V2_BYBIT_REST_PORT=1` on prod; reads still mixed | Phase 2A1–2A8 | Prod flag on; cutover partial | **PARTIALLY_IMPLEMENTED** |
| **Exchange position authority** | `positions/`, `hlm_position_authority_v1` shim | Confirmed store | Modular store; legacy integration shim | Reconcile, worker, flat lifecycle | 3b.1–3b.2 **dev** | REAL reconcile active | **COMPLETE_AND_RUNTIME_ACTIVE** (hybrid shim) |
| **Exchange order authority** | `execution/order_ownership`, OM bridges | Logical order identity | Modular + shim | Executor, hedge execution | 3a **dev** | REAL verified historically (tg15 baseline) | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **CentralStateDerivationEvaluator** | `core/state_machine/derive.py` | Typed derive API | Wraps `build_central_state_snapshot` | **None** on prod dashboard | 3d tests | N/A | **COMPLETE_BUT_NOT_INTEGRATED** |
| **State snapshot derive** | `snapshot_derive.py`, `lifecycle_merge.py`, `hlm_central_state_snapshot_v1` shim | S0–S10 + substates | **COMPLETE** | Via shim re-exports; hedge lifecycle merge | 5b.1, equivalence tests | Implicit in REAL flows | **COMPLETE_AND_RUNTIME_ACTIVE** (functions, not evaluator class) |
| **Lifecycle merge** | `lifecycle_merge.py`, `hlm_hedge_lifecycle_v1` | Hedge/partial TP/CR/RH substates | **COMPLETE** | Hedge lifecycle module | P6/state tests | REAL partial TP/RH traces | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **evaluate_trade_coordinator** | `coordinator_evaluate.py`, `hlm_trade_coordinator_v1` | Action choice, gates | **COMPLETE** body | Authorization modules, exit coordination, shadow hooks — **not** single worker tick | 3e, P5/P6 tests | REAL partial | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **CentralTradingManagerEvaluator** | `decide.py`, intents/models | Typed decision API | **COMPLETE** | **None** on prod | 3e.1–3e.4 **dev** | Harness only | **COMPLETE_BUT_NOT_INTEGRATED** |
| **Trade coordinator facade** | `coordinator_facade.py`, runtime ports | Wiring + shadow | **COMPLETE** | `hlm_hedge_execution_v1` (auth/shadow) | 3e tests | Enforcement/shadow on prod | **LEGACY_COMPATIBILITY_REQUIRED** |
| **IntegratedTradingExecutionPipeline** | `execution/integrated_trading_pipeline.py` | Harness: decide→calc→safety→port | **COMPLETE** for harness scope | **None**; `ChartLineExecutionSynchronizer.pipeline=None` | 3e.2 integration tests | Not on REAL path | **COMPLETE_BUT_NOT_INTEGRATED** |
| **HlmLiveRealExecutor** | `execution/real_executor.py`, `hlm_live_real_execution_v1` | Production REAL writes | **COMPLETE** | Worker/autonomous executor | 3a tests | **Personally verified** baseline + partial C01–C03 | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Hedge Open** | `strategy/hedge/`, `hlm_hedge_execution_v1`, live hedge modules | F1 qty + execution | Calculator **COMPLETE**; orchestration legacy | Hedge execution service | 1b.2, e2e tests | REAL Hedge Open verified | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Partial TP** | `strategy/partial_tp/`, live partial modules | F2 | Calculator **COMPLETE** | Live partial TP paths | 1b.3 | REAL + C01 overlay trace | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Re-Hedge** | `strategy/rehedge/`, `hlm_live_rehedge_qty_v1` | F4 + amend | **COMPLETE** math; aggregation legacy | Re-hedge execution | 1b.4, dynamic tests | REAL trace | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Close Rest** | `strategy/close_rest/`, bind/execution v1 | Qty/offset | **COMPLETE** math; bind legacy | Close rest bind/execution | 1b.5 | REAL (scoped) | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Dynamic BE** | `strategy/break_even/`, `hlm_combined_be_v1`, dynamic_be auth | Combined BE | **COMPLETE** | `hlm_live_real_dynamic_be_authorization_v1` + coordinator | 1b.1 | REAL BE tests exist | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Primary entry** | `strategy/entry/`, prepare modules | F0 validation/qty | **COMPLETE** calculators | Entry prepare/conditional | 1b.6 | LONG primary REAL; SHORT mock-heavy | **PARTIALLY_IMPLEMENTED** (SHORT parity) |
| **Primary exit / long exit** | `execution/long_exit_recovery`, evidence modules | REST recovery | Modular **COMPLETE** | Executor paths | Tests | LONG-focused REAL | **PARTIALLY_IMPLEMENTED** |
| **Native amendment** | Executor amend paths, confirm modules | Exchange amend | Modular confirms + legacy | Live amend modules | Latency research docs | REAL dragging (C03) | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Session persistence** | `persistence/real_session_store`, `session_revision` | Atomic save semantics | **COMPLETE** modular | Store shim, worker saves | 3c.2, 5b.8 | REAL; stale session known issue | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Order-map ownership** | chart sync, preview, `hlm_live_real_chart_*` | Chart order_map | Legacy authoritative | Chart sync modules | 4a.3 harness | REAL chart binding | **LEGACY_COMPATIBILITY_REQUIRED** |
| **Preview ownership** | `preview/service.py`, `hlm_live_preview_*` | Preview read model | Modular read; legacy writes | Preview sync | 4a.1 | REAL previews | **LEGACY_COMPATIBILITY_REQUIRED** |
| **Chart integration (V2 flag)** | `chart/dashboard_api_bridge.py`, `hlm_v2_chart_line_dashboard_integration_v1.py` | Trading box, drag writer, lifecycle hooks | **COMPLETE** behind flag | `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION=1` on prod | 4a.2–4a.4 **dev** | C01–C03 chart fixes | **PARTIALLY_IMPLEMENTED** |
| **Trading Box** | `build_trading_box_v2` in chart bridge | Server-side box payload | **COMPLETE** read compose | API when flag on | Phase 4 docs | Browser verified (golden doc) | **IMPLEMENTED_BUT_NOT_SUFFICIENTLY_VERIFIED** (full lifecycle) |
| **Central reconciliation evaluator** | `reconciliation/evaluator` + harness | Evidence-only reconcile | **dev verified** | Legacy terminal polling authoritative | 3b.4 | Prod uses legacy terminal | **COMPLETE_BUT_NOT_INTEGRATED** |
| **Central safety** | `safety/evaluate_central_execution_safety` | Injected snapshot safety | **COMPLETE** | Legacy guards still gate writes | 3a.3 | REAL gates active via shims | **LEGACY_COMPATIBILITY_REQUIRED** |
| **Accounting** | `accounting/`, setup ledger shim | Fees, ledger | **COMPLETE** body | Worker engine | 3c.1 | REAL | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Component logging** | `observability/` | Structured component logs | **COMPLETE** | Partial wiring at boundaries | 1c | Prod observability env on | **PARTIALLY_IMPLEMENTED** |
| **Main execution trace** | `hlm_execution_trace_v1` | FULL trace | Legacy pipeline | Prod `HLM_EXECUTION_TRACE_MODE=FULL` | Trace tests | REAL slices in `research/hlm_real/` | **COMPLETE_AND_RUNTIME_ACTIVE** |
| **Isolated private WS worker harness** | `reconciliation/isolated_private_ws_worker.py` | Offline integration | **COMPLETE** | Not production | 2B6, 3e | N/A | **COMPLETE_BUT_NOT_INTEGRATED** |
| **Trading Box + worker lifecycle sync** | `chart/lifecycle_sync.py` | Post-fill chart lines | **COMPLETE** harness | Worker **not** cut over (LEG-032) | 4a.4 | Not proven on prod worker | **COMPLETE_BUT_NOT_INTEGRATED** |

Rows marked **NOT_PROVEN** where evidence is insufficient: end-to-end **SHORT-primary REAL** lifecycle on production; full **automatic** chart lifecycle on worker default path; **uncertain native amend** branch (C02).

---

## Task 4 — Legacy replacement map (summary)

Full living register: [LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md). Per-component intent in [MIGRATION_MAP.md](MIGRATION_MAP.md).

| Modular target | Legacy surface | Legacy still active? | Modular equivalent ready? | Bridge needed? |
|----------------|----------------|---------------------|---------------------------|----------------|
| `coordinator_evaluate` | `hlm_trade_coordinator_v1` | Yes — **production entry** | Yes — same function | Shim until import path cutover |
| `snapshot_derive` | `hlm_central_state_snapshot_v1` | Yes | Yes | Shim |
| `CentralTradingManagerEvaluator` | coordinator + hedge orchestration | Orchestration active; **typed API unused** | Intents exist; execution still legacy | Full pipeline or per-action cutover TBD |
| `IntegratedTradingExecutionPipeline` | `HlmLiveRealExecutor` + `hlm_hedge_execution_v1` | **Yes — productive** | Harness-complete; SHORT close-rest create blocked in enrich | **Major** — not drop-in |
| `real_session_store` | `hlm_live_real_store_v1` | Yes | Yes | Shim + worker ledger files |
| `chart/*` | preview + chart sync modules | Yes — writes `action_lines` | Read/compose + harness sync | Flag + worker cutover |
| `exchange/bybit/rest` | bundle + readonly parsers | Yes | Dev-accepted port | Transport + pagination |
| `websocket/private` | worker_ws + private service | Yes | Event modules migrated | Transport owner legacy |

**Duplication note:** Coordinator decision function is **single** (`evaluate_trade_coordinator`); `CentralTradingManagerEvaluator.decide` adds typing/logging only — parallel wrappers, not parallel business logic.

**Do not retire without proof:** `hlm_order_ownership_v1` file-path fallback (LEG-025); worker ledger split files (LEG-029); production chart `order_map` writers (LEG-030).

---

## Task 5 — Central execution path analysis

### Why these are not the productive order path

| Symbol | Role | Production status | Reason |
|--------|------|-------------------|--------|
| `CentralStateDerivationEvaluator.derive` | Typed snapshot API | **Disconnected** | Production imports `build_central_state_snapshot` / `lifecycle_merge` via shims (`hlm_central_state_snapshot_v1`, `hlm_hedge_lifecycle_v1`). Evaluator adds observability wrapper only. |
| `CentralTradingManagerEvaluator.decide` | Typed intents | **Disconnected** | Zero dashboard imports. Production calls `evaluate_trade_coordinator` through `hlm_trade_coordinator_v1` from **authorization/coordination modules** (`hlm_live_real_initial_tp_authorization_v1`, `hlm_live_real_dynamic_be_authorization_v1`, `hlm_live_exit_order_coordination_v1`, `hlm_live_full_trade_closure_v1`), plus write-auth/shadow from `hlm_hedge_execution_v1` — not a unified `decide()` tick. |
| `IntegratedTradingExecutionPipeline.run_tick` | Calc + safety + port batch | **Disconnected** | `ChartLineExecutionSynchronizer` sets `pipeline=None`; docstring scope is fake-exchange harness. Production uses `HlmLiveRealExecutor` and distributed live modules per action family. |

### Relationship to active path

```
Session + open orders + reconcile
  → build_central_state_snapshot / lifecycle_merge (modular functions, legacy call sites)
  → evaluate_trade_coordinator (modular body, legacy facade + per-action authorization calls)
  → require_coordinator_write_authorization / pending intent / shadow (modular ports)
  → hlm_hedge_execution_v1 + hlm_live_* execution modules
  → HlmLiveRealExecutor (modular) + safety shims
```

`IntegratedTradingExecutionPipeline` would **centralize** calculator enrichment and safety request building already duplicated across live modules. It is **not** a second approved architecture — it is the **Phase 3e integration harness**. Swapping it in without retiring legacy per-action orchestration risks **adding a layer** unless cutover is scoped action-by-action with regression proof.

### Simplification assessment

- **Evaluator class wrappers:** Wiring them on production **without** removing legacy calls would **not** simplify — duplicate entry points.
- **Pipeline:** Could simplify **if** it replaces hedge/entry/exit dispatch **and** proven parity per action — currently **not** simpler than status quo because live modules encode exchange-specific edge cases (confirm modules, native amend, coordinator enforcement hooks).

**Conclusion:** Implementations are largely **complete but disconnected** at the **facade/pipeline** layer; **business logic** is already **runtime active** via functions and shims. Integration gap is **wiring and retirement**, not missing calculators.

---

## Task 6 — Business behavior preservation evidence

### Test coverage (production-oriented)

| Behavior | Primary tests / evidence | REAL personal verify |
|----------|-------------------------|----------------------|
| REAL START | `test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py`, clean-start RCA docs | Baseline `0bc51292` (frozen tag) |
| LONG primary flow | `test_hlm_final_e2e_functional_acceptance_v1.py`, P3/P5/P6 suites | Baseline + C01–C03 partial |
| SHORT primary | `test_strategy_direction_parity.py`, `research/hlm_real/HLM_V1_SHORT_PRIMARY_S*` mock reports | **Mock-heavy**; REAL SHORT not established |
| Hedge Open | hedge execution tests, coordinator enforcement | REAL (operator) |
| Partial TP | partial TP / reuse tests | REAL trace tg11 |
| Re-Hedge | `test_hlm_dynamic_rehedge_v1.py` | REAL trace |
| Close Rest | `test_hlm_automatic_close_rest_v1.py` | Scoped REAL |
| Dynamic BE | `test_hlm_tg8_real_be_execution_path_v1.py` | REAL tests exist |
| Native amend | latency research, drag harness tests | REAL drag (C03); C02 branch not exercised |
| Chart binding / overlays | chart sync tests, C01 trace | Partial TP overlay trace |
| RESET | `test_hlm_safe_reset_setup_v1.py`, chart reset tests | Documented; not full checkpoint |
| Exchange confirmation / unknown safety | PA tests, P1HFB, terminal polling tests | REAL traces; post-manual-flat mismatch documented |

**V2 modular tests:** `tests/hlm_v2/` — **132** Python files; phase acceptance claims **mandatory legacy gates PASS** on dev ([KNOWN_LEGACY_REGRESSION_BASELINE.md](KNOWN_LEGACY_REGRESSION_BASELINE.md) — 8 known failures documented).

### REAL traces suitable for offline analysis (not full deterministic replay engines)

| Artifact | Use |
|----------|-----|
| `research/hlm_real/HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_TRACE_SLICE_20261218/` | Condensed timeline tg11 DOGEUSDT |
| `HLM_EXECUTION_TRACE_MODE=FULL` production config | Rich component traces when captured |
| `HLM_OBSERVABILITY_LOG_ROOT` on prod | File logs (mutable; not in recovery archive) |
| Frozen baseline checkpoint `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261212` | Reference commit `0bc51292` |

**Replay limitation:** No single approved **deterministic offline replay harness** covering full REAL worker + exchange; traces support **RCA and parity audits**, not autonomous replay certification.

---

## Task 7 — Final planning report

### A. Original approved V2 architecture summary

Controlled migration from legacy `dashboard/research_charts/hlm_*` to `src/hlm` **by domain**, preserving one authoritative function per concern, with phase-gated **dev verification** before production cutover. Production remains legacy-orchestrated while modular **bodies** moved under `src/hlm` (Phase 5b physical migration for SM/TM). Typed evaluators and integrated pipeline are **integration targets** for harnesses and future cutover — not alternate architectures.

### B. Complete component readiness matrix

See **Task 3** table (condensed). Full inventory linkage: LEG-001–LEG-033.

### C. Production vs intended V2 responsibility map

| Intended V2 center | Actual production center |
|--------------------|---------------------------|
| `CentralStateDerivationEvaluator` | `build_central_state_snapshot` functions |
| `CentralTradingManagerEvaluator` | `evaluate_trade_coordinator` + distributed authorization |
| `IntegratedTradingExecutionPipeline` | `HlmLiveRealExecutor` + `hlm_hedge_execution_v1` chain |
| `CentralReconciliationEvaluator` | Legacy terminal polling + post-fill modules |
| V2 REST/WS ports | Legacy transport with selective modular normalizers |
| ChartLineManager writer default | Legacy preview/chart sync (+ flag-gated V2 API bridge) |

### D. Legacy-to-modular replacement map

See **Task 4** and [MIGRATION_MAP.md](MIGRATION_MAP.md).

### E. Missing interfaces and integration gaps

1. Production worker **unified tick** does not consume `TradingDecisionRequest` / `CentralTradingStateView`.
2. `IntegratedCentralStateSnapshot.to_trading_state_view()` path not on worker loop.
3. Chart **4a.4** worker lifecycle sync not default on production.
4. V2 REST **production cutover** blocked per Phase 2 acceptance (pagination, readiness).
5. SHORT close-rest **automatic create** explicitly blocked in V2 enrich (documented in 3e.2).
6. `flat_position_lifecycle.py` **prod ≠ DEV** (1 file) — integration drift risk.
7. Eleven **dashboard hlm_* modules** differ prod vs DEV — byte-deploy hybrid.

### F. Existing test and verification coverage

- **Dev:** Phase 1–5 acceptance docs; `tests/hlm_v2` + mandatory legacy gate scripts referenced in checkpoints.
- **REAL:** Frozen V1 baseline; partial V2 C01–C03; trace slices — **not** full lifecycle sign-off.
- **Architecture enforcement:** `test_architecture_import_graph.py`, package structure tests.

### G. Unresolved architectural decisions (require operator)

1. **Cutover unit:** per-action pipeline vs full `run_tick` vs retain legacy orchestration indefinitely with shim deletion only.
2. **SHORT-primary REAL** acceptance criteria before enforcing V2 enrich paths on production.
3. **Chart writer suppression** (`legacy_preview_line_writes_suppressed`) rollout beyond flag-gated API.
4. **Worker ledger** atomic persistence vs split files on production.
5. **REST/WS transport** ownership timeline (legacy vs `HLM_V2_BYBIT_REST_PORT` default).
6. **Session staleness** policy after manual external flat (persistence vs reconcile) — observed in C01–C03 traces, not resolved.

### H. Components that can remain unchanged (evidence-based)

- Strategy calculators (`strategy/*`) — parity verified, bridges stable.
- `evaluate_trade_coordinator` **function body** — already authoritative.
- `build_central_state_snapshot` / `lifecycle_merge` — already authoritative.
- `HlmLiveRealExecutor` — production REAL path; pipeline is not a drop-in replacement.
- Safety shims until explicit port-only cutover (LEG-025 constraints).
- Frozen personally verified baseline tag `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` reference — do not overwrite.

### I. Dependencies between migration stages

```mermaid
flowchart TD
  P1[Phase 1 calculators + observability]
  P2[Phase 2 exchange ports dev accepted]
  P3[Phase 3 execution safety reconcile accounting]
  P5B[Phase 5b SM/TM physical migration]
  P3E[Phase 3e TM harness + pipeline]
  P4A[Phase 4a chart read compose + harness sync]
  P1 --> P5B
  P5B --> P3E
  P3 --> P3E
  P1 --> P4A
  P3E --> P4A
  P2 --> P3
```

Production cutover for any stage **depends on** prior stage regression + REAL scope approval — not on DEV acceptance alone.

### J. Feasibility without full redesign

**Assessment:** Completing **approved V2** is **feasible** as **incremental cutover** of wiring and shim retirement because **~248/248** `src/hlm` production files already match DEV and modular bodies power REAL flows. Remaining work is **integration and verification**, not greenfield architecture.

**Risk:** Forcing `CentralTradingManagerEvaluator` + `IntegratedTradingExecutionPipeline` as a **monolithic** production tick **without** per-action parity would **add layer complexity** and duplicate orchestration already in `hlm_live_*` modules.

### Smallest independently verifiable integration boundary (identification only)

**Candidate:** **Chart API bridge read-path + trading_box_v2 compose** under existing `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION=1` — already armed on production, modulo C01–C03 fixes; bounded surface (`hlm_v2_chart_line_dashboard_integration_v1.py` → `hlm.chart.dashboard_api_bridge`); verifiable via HTTP/status payloads and browser without changing order execution authority.

**Alternative candidate:** **Normalize-only private WS imports** (already active) — verification-only, no decision authority move.

**Not recommended as smallest:** Full `IntegratedTradingExecutionPipeline.run_tick` production cutover — too many action-family edge cases in one boundary.

---

## References

- Recovery checkpoint: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/`
- Agent 2 architecture audit: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_AGENT2_ARCHITECTURE_AUDIT_20261218/AUDIT_REPORT.md`
- Chart recovery B1 audits: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218/HLM_V2_B1_*.md`

**END — STOP for joint architecture review.**