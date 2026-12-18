# HLM V2 — component development roadmap (M5)

**Preservation date:** 2026-12-18  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**  
**Source artifact:** `HLM_V2_M5_ORIGINAL_REPORT.txt` (operator-recovered ChatGPT planning session)  
**Artifact integrity (SHA256, no trailing newline):** `dbfc855fdb7383588ed7ac857a559ecb8013a9c058b24472e3ec5489c3101203`  
**Related:** [M4 verification specification](HLM_V2_M4_COMPONENT_VERIFICATION_SPECIFICATION.md) · [M3 architecture](HLM_V2_M3_APPROVED_TARGET_ARCHITECTURE.md) · [M3.1 business logic](PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md)

---

## Current canonical authority (supersedes historical references below)

| Field | Value |
|-------|--------|
| **Active branch** | `hlm-v2` |
| **Active source root** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Immutable functional recovery bytes** | `b624027770272e868d131dd722fd29a9e4d2ddb8` · tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |
| **1038-path functional manifest** | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_SINGLE_SOURCE_BASELINE_20261218/manifests/source_post.sha256` |
| **Architecture documentation checkpoint (historical evidence)** | `6fc93e479e94edb46ffb4aecffb2c77ea9ca36ef` |

References in the preserved body to `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`, branch `feature/hlm-modular-v2-v1`, DEV-vs-production byte parity workshops, or tree synchronization are **historical planning evidence only**. The **sole active HLM development authority** is `hlm-v2` at the canonical repository root above. Prior DEV-alignment proposals are **superseded**; no historical source transfer is authorized.

### Functional development baseline (operator resolution 2026-12-18)

The historical **`BASELINE_DECISION_REQUIRED`** item in §G and §J of the preserved roadmap is **RESOLVED** and **SUPERSEDED** by the approved single-source authority decision. The **sole functional development baseline** is the normalized **1038-path** source inventory on branch **`hlm-v2`** at the canonical repository root. No DEV/backend alignment, historical source synchronization, chart-byte transfer, or baseline workshop is required before component assignments.

Tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` @ `b6240277` remains an **immutable functional recovery reference**; it does not authorize a parallel development lineage.

**First component assignment after M6:** Phase 1 — Public WebSocket, Private WebSocket, and REST — verification-only initially. All other unresolved business decisions in the preserved body remain assigned to their relevant future phases (§E, §J).

### Simplified development workflow (operator-approved 2026-12-18, M6)

Each component package: scope file → implement minimal approved change → assignment-listed regression → component logs → independent diff → checkpoint Git → operator REAL acceptance (decisive) → separate production approval. No historical regression framework recovery. Production functional edits require safe maintenance window (not disarm-only). Assignment scope enforcement is **mandatory** at commit (see `hlm_assignment_scope_staged_v1.py`).

### Binding clarifications (preservation assignment)

1. Regression: assignment-specific commands (Gate E option B); document unavailable historical gates; preserved references to monolithic gate scripts are historical where absent on tree.  
2. Component logging verification is required for **every** component development package.  
3. Environment flags alone are **insufficient** for technical exchange/production isolation.  
4. Documented test coverage does **not** imply pass on the current baseline.  
5. Verify and preserve functional components; only demonstrated defects justify correction.  
6. **M6** technical protection verification is mandatory before functional implementation.  
7. Production activation and personal REAL acceptance require **separate** operator approval.  
8. Authenticated exchange verification and historical REAL session inconsistencies remain **deferred**.

---

## Preserved roadmap (verbatim)

The following section is the complete approved M5 report. Do not treat summaries elsewhere as normative if they differ.

---

## A. Protocol confirmation

| Item | Value |
|------|--------|
| **Global Master Development Protocol** | **V1.0.2** |
| **HLM Master Operating Protocol** | **V5** |
| **Mode** | **CONTROLLED**, **READ_ONLY_PLANNING** — no implementation authorization |
| **Architecture** | `6fc93e479e94edb46ffb4aecffb2c77ea9ca36ef` |
| **Production recovery bytes** | `b624027770272e868d131dd722fd29a9e4d2ddb8` |

---

## B. Component classification matrix

Evidence: M2.1–M2.9, M3 (`HLM_V2_M3_APPROVED_TARGET_ARCHITECTURE.md`), M4 (chat spec), M2 index discrepancies, C01–C03 checkpoint.

| Component | Classification | M2–M4 evidence (summary) |
|-----------|----------------|-------------------------|
| Public WS | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED (chart hot-path coupling) | M2.1; modular `test_exchange_bybit_websocket_public_*` |
| Private WS | VERIFY_AND_KEEP; LOGGING_COMPLETION_REQUIRED; TEST_COMPLETION_REQUIRED | M2.1, M2.9; prod `test_hlm_p6_ws*`, `test_hlm_tg20_ws_*` |
| REST transport | VERIFY_AND_KEEP; LOGGING_COMPLETION_REQUIRED | M2.1; `test_exchange_bybit_rest_*`, trace root-cause |
| Exchange Data Authority | VERIFY_AND_KEEP; BOUNDARY_REFINEMENT_REQUIRED (bundle vs PA) | M2.2; compose + prepare tests |
| Persistence | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED | M2.7; `test_real_session_store`, revision tests |
| Accounting | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED (full-cycle replay) | M2.2/2.5; tg21 gate, modular foundation |
| State Machine | VERIFY_AND_KEEP; BOUNDARY_REFINEMENT_REQUIRED; BUSINESS_DECISION_REQUIRED (BL-19) | M2.3; equivalence tests; coordinator qty divergence (index #1) |
| Trading Manager | VERIFY_AND_KEEP; BOUNDARY_REFINEMENT_REQUIRED; BUSINESS_DECISION_REQUIRED (U-04) | M2.4; P5 enforcement gate |
| Order Preparation | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED | M2.6; P1HC, P3, auto matrix |
| Order Execution | VERIFY_AND_KEEP; LOGGING_COMPLETION_REQUIRED (`hedge_line_timing` persist); TEST_COMPLETION_REQUIRED | M2.6/M2.9; E2E/dry-run; **2926 ms** gap (insufficient trace) — **not** SPECIFIC_FUNCTIONAL_CORRECTION without new RCA |
| Primary Entry | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED (T03 deferred) | M2.5; P1HC; BL-22 |
| Initial TP | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED (SHORT REAL) | M2.5/2.8; tg20 initial TP tests |
| Hedge Open | VERIFY_AND_KEEP; LOGGING_COMPLETION_REQUIRED; TEST_COMPLETION_REQUIRED | M2.5/2.6; verified hedge create path |
| Partial TP | VERIFY_AND_KEEP; BUSINESS_DECISION_REQUIRED (U-03); TEST_COMPLETION_REQUIRED; BOUNDARY_REFINEMENT_REQUIRED (preview vs P1HFG) | M2 index #2; native amend + C01 append tests |
| Re-Hedge | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED | M2.5; dynamic rehedge; T10/T11 coord tests (DEV) |
| Close Rest | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED | M2.5; automatic close rest; tg20 defer |
| Dynamic BE | VERIFY_AND_KEEP; BUSINESS_DECISION_REQUIRED (BL-18, DL-006, DL-007); TEST_COMPLETION_REQUIRED | M2.5; P5a BE; BL-18 vs productive DL-007 |
| Trade Exit / completion | VERIFY_AND_KEEP; BUSINESS_DECISION_REQUIRED (BL-18/19/20); TEST_COMPLETION_REQUIRED | Dry-run S10; unified release candidate |
| Preview | VERIFY_AND_KEEP; TEST_COMPLETION_REQUIRED | M2.7/2.8; drag/prepare regressions |
| Chart | **VERIFY_AND_KEEP only** (protected) | M2.8; golden `b935c510`; C01–C03 |
| Trading Box | **VERIFY_AND_KEEP only** (protected) | M2.8; browser/tg11 partial Ev |
| Component logging | LOGGING_COMPLETION_REQUIRED; TEST_COMPLETION_REQUIRED | M2.9; observability tests |
| Central execution trace | VERIFY_AND_KEEP; LOGGING_COMPLETION_REQUIRED (timing persist policy) | M2.9; trace v1/e2e tests |

**No component** is classified **SPECIFIC_FUNCTIONAL_CORRECTION_REQUIRED** on evidence alone from M0–M4 (discrepancies are documented as reconciliation/decision items, not proven defects). Timing/overlay lag concerns remain **investigation**, not approved correction.

---

## C. Dependency-ordered development roadmap

Operator order **fixed** (no reorder). Each phase ends with: component logs acceptable per A10, tests per M4 gates, mandatory legacy script where applicable, **STOP** if scope expands.

| Phase | Scope | Primary outcome |
|-------|--------|-----------------|
| **1** | Public WS, Private WS, REST | Transport verified; modular + productive ingest documented; no live writes |
| **2** | Exchange Data Authority | Bundle/PA boundaries clear; compose + reconcile tests green |
| **3** | Persistence + Accounting | Session revision/gen + ledger gates; isolated tmp_path pattern documented |
| **4** | State Machine | Derive equivalence vs productive; document dual-write/hint; **gate BL-19** before exit-phase tests |
| **5** | Trading Manager | Coordinator enforcement regression; pending-intent contracts |
| **6** | Order Preparation + Execution | Dry-run/E2E slices; trace writer unchanged; timing persist **decision** before new asserts |
| **7** | Primary Entry + Initial TP | T02/T04; SHORT mock extension |
| **8** | Hedge Open | T05–T06; logging marks policy |
| **9** | Partial TP | **Blocked on U-03** for normative qty tests; C01 verification-only |
| **10** | Re-Hedge + Close Rest | T10/T11 reuse DEV coord tests; REAL CR personal gap = test only |
| **11** | Dynamic BE + Trade Exit | **Blocked on U-01/U-02/BL-19** for BL-18-aligned behavior |
| **12** | Full-system verification | Mandatory gates + dry-run lifecycle + architecture AST; personal REAL scope doc (Gate J separate) |

**Chart / Trading Box:** regression-only in phases that touch presentation; **no migration phase** in roadmap unless separate operator decision (A09).

---

## D. Minimal development packages (condensed)

For each phase, default package type is **verification-only** unless a row lists **necessary change**.

### Phase 1 — Transport (WS + REST)

| Field | Content |
|-------|---------|
| Productive | `hlm_worker_ws_v1.py`, `hlm_worker_engine_v1.py`, Bybit OM/REST wrappers (M2.1) |
| Modular | `src/hlm/exchange/bybit/{rest,websocket}` |
| Authority | Ingest + transport; WS not sole order authority |
| Preserve | Obs reason codes, redaction, fail-soft trace |
| Change | **None** unless execution finds routing gap |
| Scope (if needed) | Exchange modules + worker WS only |
| Reuse tests | `test_exchange_bybit_websocket_private_*`, `test_exchange_bybit_rest_*`, `test_hlm_p6_ws6a_*` |
| Missing | End-to-end private WS → worker outcome golden (optional) |
| T scenarios | Safety matrix (WS dedupe, reconnect) |
| Done when | Modular + prod trace tests listed in plan pass; REST/WS logs show expected `event_name`s |
| STOP | Any chart/executor change required to pass transport tests |

### Phase 2 — EDA

| Field | Content |
|-------|---------|
| Productive | `snapshot_compose`, bundle readers, PA integration (M2.2) |
| Modular | `src/hlm/exchange/bybit/rest/snapshot_compose.py`, positions |
| Preserve | Sequential compose behavior until approved perf change |
| Change | **Boundary refinement only** — document PA vs bundle ownership (no code unless defect proven) |
| Reuse | `test_exchange_bybit_rest_snapshot_compose.py`, `test_hlm_p1hc_*` |
| Missing | None essential if gates pass |
| STOP | BL-22 exchange evidence rule changes |

### Phase 3 — Persistence + Accounting

| Field | Content |
|-------|---------|
| Productive | `hlm_live_*_store`, worker persist, dual-write snapshot (M2.7) |
| Modular | `src/hlm/persistence/real_session_store.py`, accounting ledger |
| Preserve | Atomic write, revision, `serialized_setup`, intermediate saves |
| Change | **None** without persist failure RCA |
| Reuse | `test_real_session_store.py`, `test_accounting_*`, tg21 gate |
| T | T20 RESET via `test_safe_reset_setup_v2.py` |
| STOP | Removing dual-write without equivalence proof |

### Phase 4 — State Machine

| Field | Content |
|-------|---------|
| Productive | `derive_hlm_main_state`, lifecycle merge (M2.3) |
| Modular | `src/hlm/core/state_machine` |
| BUSINESS_DECISION | BL-19 representation (U-10) before new exit-phase assertions |
| Change | **None** until BL-19 decided |
| Reuse | `test_state_machine_equivalence.py`, dry-run S10 |
| STOP | Second SM or forced linear transitions |

### Phase 5 — Trading Manager

| Field | Content |
|-------|---------|
| Productive | `hlm_trade_coordinator_v1`, gates (M2.4) |
| Modular | `src/hlm/core/trading_manager` (foundation tests only) |
| Preserve | Pending intent, multi-action ticks, **not** harness pipeline as authority |
| BUSINESS_DECISION | U-04 qty precedence — blocks **normative** coord vs SM tests only |
| Reuse | `test_hlm_trade_coordinator_p5_enforcement_v1.py` (mandatory) |
| STOP | Replacing coordinator with IntegratedTradingExecutionPipeline |

### Phase 6 — Order Prep + Execution

| Field | Content |
|-------|---------|
| Productive | `HlmLiveRealExecutor`, prepare/rebuild, confirm (M2.6) |
| Preserve | Unknown outcome semantics, ownership, gen |
| LOGGING | U-05/U-06: **timing persist + trace mode** — policy decision, not silent code |
| Reuse | E2E acceptance, dry-run lifecycle, execution trace tests |
| Missing | JSONL assert for `hedge_line_timing` **after** operator approves persistence (A10) |
| STOP | New executor/OM |

### Phases 7–11 — Strategy components

Shared pattern: **VERIFY_AND_KEEP**; calculators + legacy MODS gates; replay via `test_real_dry_run_full_lifecycle.py` / `test_long_primary_complete_trading_chain_integration_v1.py`.

| Phase | Blocker | Essential missing (verification) |
|-------|---------|-----------------------------------|
| 7 Entry/Initial TP | BL-22 for T03 | SHORT-primary REAL parity (U-11) |
| 8 Hedge Open | None for verify | Optional trace span policy |
| 9 Partial TP | **U-03** | Normative qty tests; C01 server+client integration test (verification) |
| 10 RH/CR | None for T10/T11 mock | T12 partial fills (BL-22) |
| 11 Dynamic BE/Exit | **U-01, U-02, BL-19** | BL-18 vs DL-007 test expectations |

### Phase 12 — Full system

- Run `hlm_v2_mandatory_legacy_regression_gates_v1.sh` + scoped `tests/hlm_v2/` + dry-run both directions.
- M4 Gates A–I mandatory per assignment; Gate J separate.

### Protected — Chart / Trading Box (parallel regression track)

| Field | Content |
|-------|---------|
| Change | **Forbidden** without separate operator decision |
| Verify | M4 matrix; C01–C03 contracts |
| C02 note | See §F — **no implementation reopen** |
| Reuse | Partial TP overlay unit tests, drag/reset/browser tests |
| Missing | Automated uncertain-amend **integration** test (verification gap only) |

---

## E. Business decision dependency matrix

| Decision | Earliest blocked package | Does **not** block earlier phases |
|----------|--------------------------|-----------------------------------|
| **BL-18 vs DL-007** (U-01) | **11** Dynamic BE / Trade Exit | 1–10 verify-only |
| **DL-006** (U-02) | **11** (with BL-18) | 1–10 |
| **BL-19** (U-10) | **4** (exit-phase SM asserts), **11** | 1–3, 5–10 structural verify |
| **BL-22** deferred edges | **7** T03, **9** T08/T12, parts of **6** unknown-outcome matrix | Happy-path T02/T05/T10/T11 |
| **Partial TP basis** (U-03) | **9** normative Partial TP tests | Calculators, C01 overlay mechanics, phases 1–8 |
| **SM vs coordinator qty** (U-04) | **5** normative cross-check tests; affects **9** coord qty | Independent module tests 1–4 |
| **SHORT-primary REAL** (U-11) | **7+** personal REAL Gate J; mock SHORT dry-run **not** blocked | Phases 1–6 |
| **Timing persist** (U-05, A10, BL-23) | **6** new JSONL assertions; **8** hedge timing RCA | Phases 1–5 without new timing asserts |
| **Trace STANDARD vs FULL** (U-06) | **6+** production logging policy; test env can stay FULL | Local dev verify with env documented |
| **Chart dual drag / V2 flag** (U-07, U-08) | **Protected** chart assignments only | All backend phases if chart untouched |

---

## F. Test and logging completion requirements (M4 + M5 bindings)

1. **Mandatory gates** (`hlm_v2_mandatory_legacy_regression_gates_v1.sh`) remain **per-assignment Gate E**, not optional at milestones.
2. **Component log verification** required for every completed package (including verify-only): demonstrate routing + redaction + fail-soft per M2.9.
3. **Evidence types:** distinguish file exists vs historical PASS vs not executed this session vs personal REAL (tg11/C01–C03 partial only).
4. **C02 reconciliation:** Checkpoint confirms C02 **deployed** and **confirmed-amend** path exercised in REAL; **uncertain** branch **not** exercised in personal REAL. M4 “missing test” means **no automated test** found for `keep_pending`/`needs_reconcile` in test tree — **verification gap only**. **Do not** reopen C02 code without defect evidence; optional future **test-only** assignment for uncertain branch.
5. Missing coverage **does not** authorize functional changes.
6. `HLM_FORBID_LIVE_EXCHANGE_WRITES` etc. are **necessary not sufficient** for isolation (M6 enforces).
7. **I–I:** commit, tag, push, remote verify per A13.
8. Production deploy: separate approval.

---

## G. Baseline integrity prerequisites

| Prerequisite | Status |
|--------------|--------|
| Canonical worktree + branch | `hlm-modular-v2-dev` @ `feature/hlm-modular-v2-v1` |
| DEV HEAD (architecture docs) | `6fc93e47` |
| Frozen **functional** bytes | `b6240277` on production tree — **not** identical to DEV HEAD for chart/C01–C03 paths |
| Implementation rule | Each assignment records **candidate Git SHA** + **functional byte reference**; chart/TB work requires explicit production-byte or approved DEV parity statement |
| No prod tree writes | All dev on canonical worktree; deploy only via approved byte-deploy preflight |
| Preflight | `hlm_canonical_development_preflight_v1.py dev` before HLM edits |

**BASELINE_DECISION_REQUIRED (operator):** Whether Phase 1+ backend work proceeds on **DEV tip** while production remains **b6240277** hybrid bytes until a **documented** chart sync/deploy checkpoint — **not** resolvable by agent Git/sync in M5.

Safe **first backend verification** can proceed on DEV without matching prod chart bytes **if** assignment excludes Chart/Trading Box.

---

## H. Technical protection acceptance requirements (pre-M6)

| Control | Existing verified | Written only / unverified |
|---------|-------------------|---------------------------|
| Canonical branch/worktree | Preflight script + pre-commit hygiene | Enforcement if hooks not installed |
| Staged path hygiene | `hlm_repository_hygiene_staged_v1.py`, `test_repository_hygiene_protection.py` | Every developer machine has hooks |
| HLM staged path allowlist | `.githooks/pre-commit` | Override vars blocked without operator auth |
| No live exchange writes in tests | Gates script env vars | CI always sets them |
| Test isolation | `hlm_test_isolation_v1`, tmp_path patterns | Accidental prod `user_data` path |
| Production tree write protection | Policy + path discipline | **No OS-level immutable mount proven** |
| Assignment file scope enforcement | **Unverified** technically | Needs M6 tooling |
| Service/exchange/network block | Policy | **Not** mechanically enforced in Cursor |
| Recovery archive immutability | Policy | Not automated |
| Bypass prevention | Hook exists | `--no-verify` requires explicit operator auth |

M6 must produce **demonstrated** enforcement evidence, not checklist compliance alone.

---

## I. First candidate development assignment (not implemented)

**Recommended: Phase 1 — Verification-only transport and observability checkpoint**

| Item | Detail |
|------|--------|
| **Objective** | Confirm Phases 1 productive + modular transport/logging match M3 A02/A10 with **no** functional change |
| **Baseline** | DEV `6fc93e47`; functional reference `b6240277` for behavior claims on worker WS/REST only |
| **Allowlist (planning)** | `src/hlm/exchange/bybit/**`, `dashboard/research_charts/hlm_worker_ws_v1.py`, `hlm_worker_engine_v1.py` — **read/test only** unless defect found |
| **Unchanged** | All trading logic, chart, session schema, coordinator |
| **Tests (execute when approved)** | `test_exchange_bybit_websocket_private_lifecycle.py`, `test_exchange_bybit_rest_observability.py`, `test_hlm_p6_ws6a_queue_overflow_safety_v1.py` (prod path via dashboard pytest), mandatory gates script |
| **Logs** | Sample `websocket_private.log`, `rest_adapter.log`, trace OFF/ON per env — verify routing/redaction checklist |
| **Gates** | M4 A–I; full mandatory legacy script if any `research_charts` touched (prefer **no** touches) |
| **Recovery** | Doc-only or test-run-only commit if results recorded; if **zero** source diff, optional evidence commit in `docs/` only with operator approval |
| **STOP** | Any required code change → new RCA + revised plan; chart bytes needed → STOP for baseline decision |

Alternative if operator prefers **zero test execution first:** **BASELINE_DECISION_REQUIRED** workshop only (no assignment) until prod vs DEV chart authority is recorded.

---

## J. Blockers and decisions requiring operator approval

1. **BASELINE_DECISION_REQUIRED** — DEV tip vs `b6240277` for ongoing backend work vs chart-byte parity.  
2. **U-01 / U-02 / BL-19** — before Phase 11 and normative exit tests.  
3. **U-03** — before Phase 9 normative Partial TP assertions.  
4. **U-04** — before coordinator/SM qty conformance tests.  
5. **U-05 / U-06** — timing JSONL persistence and production trace mode.  
6. **U-07 / U-08** — any chart integration assignment (protected).  
7. **U-11** — personal REAL scope for SHORT-primary.  
8. **U-12 / M6** — technical protection verification schedule.  
9. **First assignment approval** — verification-only Phase 1 vs baseline workshop.  
10. **C02** — test gap only; **no** implementation reopen without defect.

---

**STOP** — before M6 technical protection verification or any implementation. No tests executed; no Git or source changes in M5.
