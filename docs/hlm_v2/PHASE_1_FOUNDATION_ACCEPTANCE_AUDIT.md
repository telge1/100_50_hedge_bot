# HLM Modular V2 — Phase 1 Foundation and Strategy Acceptance Audit

**Audit phase:** 1d (acceptance only)  
**Auditor context:** Independent review before Phase 2 runtime migration  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Audit HEAD:** `7b84728e`  
**Last functional extraction commit:** `85666c7f` (Phase 1b.7 G1)  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Date:** 2026-12-13 (UTC+3 local audit run)

**Restrictions honored:** No functional migration, no fixes, no production/pool/REAL changes, no tag rewrites.

---

## 1. Executive verdict

| Area | Verdict | Severity of gaps |
|------|---------|------------------|
| Phase 1b strategy calculators (math) | **Accepted with evidence gaps** | Medium — missing independent `599d08ef` fixtures for four calculators |
| Phase 1c observability foundation | **Not accepted for production-style reload** | **High** — reproduced `force=True` resource leaks |
| Architecture static enforcement | **Insufficient for Phase 2 growth** | **High** — regex legacy scan only; no `hlm.*` layer graph |
| Regression suite (V2) | **Pass** | — |
| Regression suite (mandatory legacy gates) | **Stable vs inventory** | — — 11 known failures reproduced |
| Repository hygiene policy | **Documented; partially enforced** | Medium — checkpoint session JSON in Git; untracked TG dirs |
| Phase 2 runtime migration readiness | **Not ready** | Block on observability + architecture enforcement + equivalence hardening |

**Overall:** Foundation **conditionally accepted** for continued V2 development on calculators and bridges. **Do not commence Phase 2 runtime cutover** until corrective actions in §12 are approved and implemented.

---

## 2. Baseline and Git verification

### 2.1 Canonical development

| Check | Result |
|-------|--------|
| `hlm_canonical_development_preflight_v1.py dev` | **PASS** (V2 lineage; expected non-match with unified integration worktree) |
| Branch | `feature/hlm-modular-v2-v1` |
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| Detached HEAD | No |
| `origin/feature/hlm-modular-v2-v1` | **`7b84728e`** (matches local HEAD) |
| `599d08ef` ancestor of HEAD | **Yes** |

### 2.2 Functional commits since `599d08ef` (Phase 1a → 1b.7)

| Commit | Summary |
|--------|---------|
| `759bfd02` | Phase 1a physical layout + architecture contracts |
| `55d38880` | Architecture dependency baselines in Git |
| `fc05b285` / `9cef7911` | Workspace layout + code hygiene policy |
| `169eb645` | Phase 1b.1 break-even |
| `8621596b` | Phase 1b.2 hedge F1 |
| `71a6a552` | Phase 1b.3 partial TP F2 |
| `a697fa15` | Phase 1c observability |
| `e0b8df58` | Phase 1b.4 re-hedge F4 + dynamic qty |
| `e80bbe7a` | Phase 1b.5 close rest |
| `7b0aeaa0` | Phase 1b.6 entry |
| `85666c7f` | Phase 1b.7 emergency G1 |
| `7b84728e` | Checkpoint / regression HEAD metadata (docs only) |

### 2.3 Recovery tags (modular V2 lineage)

Seventeen `recovery-*modular-v2*` tags present locally and pushed for phases 1a–1b.7 (pre + dev-verified pairs per phase). **No tags were moved or rewritten during this audit.**

### 2.4 Phase 1b.7 recovery tag timestamp discrepancy (investigation)

| Tag | Points to | Annotated tag time (`git for-each-ref`) | Issue |
|-----|-----------|----------------------------------------|--------|
| `recovery-pre-hlm-modular-v2-phase1b7-g1-emergency-20261213T231500Z` | `82a3135d` | `2026-12-13 21:30:26 +0100` | Suffix **`T231500Z`** implies 23:15 UTC; actual creation ≈ **20:30 UTC** — **local wall clock mislabeled as `Z`** |
| `recovery-hlm-modular-v2-phase1b7-g1-emergency-dev-verified-20261213T213000Z` | `7b84728e` | `2026-12-13 21:31:02 +0100` | Suffix **`T213000Z`** ≈ local time with `Z` suffix (consistent with several sibling tags e.g. 1b6 `T230000Z`) |

**Classification:** **Informational** (naming/hygiene). Tags are immutable and correctly anchored to intended commits; operators should treat `Z` suffixes on these tags as **local-time labels**, not strict UTC, and prefer `git for-each-ref --format='%(creatordate:iso8601)'` for audits.

**Additional note:** Dev-verified tag targets **`7b84728e`** (checkpoint doc) rather than **`85666c7f`** (functional G1). Functional work is contained in `85666c7f`; doc commit is audit-safe but tag semantics should be documented in future checkpoints.

### 2.5 Changed files vs `599d08ef`

- **155 paths**, ~9946 insertions / 518 deletions (mostly `src/hlm/**`, `tests/hlm_v2/**`, legacy bridges, docs, checkpoints).
- **Pool runtime application code:** No changes to frozen pool load path modules under `research/pool_recovery_*` in this diff.
- **Production-facing in diff:** TG21/TG23 checkpoint trees include **systemd drop-in copies** and **production runtime HEAD evidence text** under `hedge_line_manager_v1/reports/recovery_checkpoints/` — archival, not live `:3000` deploy.

### 2.6 Git working tree hygiene

| Item | Status |
|------|--------|
| Tracked dirty files | None |
| Untracked | `HLM_V1_TG21_*/post_recovery/`, `HLM_V1_TG23_*/CHECKPOINT.md`, `HLM_V1_TG23_*/post_recovery/` |
| Pre-commit | `.githooks/pre-commit` runs `hlm_canonical_development_preflight_v1.py staged` on HLM commits |

### 2.7 Safety guards

- V2 preflight passes on this worktree without override.
- `test_exchange_write_command_classification` and facade import guards remain in `tests/hlm_v2/test_architecture_contracts.py`.
- No `HLM_LIVE_REAL_WRITES` / production deploy actions in this audit.

---

## 3. Strategy calculator acceptance (by component)

Pure-calculator criteria: single authority, explicit I/O, deterministic, no I/O, no session mutation, no execution, no lifecycle authorization. Purity enforced per package via AST import scans in component tests (stdlib + `hlm.strategy.hedge` for shared `round_qty` where noted).

| Component | Authority | Contract | Purity tests | Independent `599d08ef` baseline |
|-----------|-----------|----------|--------------|----------------------------------|
| **Break-even** | `src/hlm/strategy/break_even/` | `BreakEvenAccountingInput`, `compute_combined_break_even`, primitives | AST scan | **Missing** — legacy tests call bridge that imports modular |
| **Hedge F1 + `round_qty`** | `src/hlm/strategy/hedge/` | `HedgeOpenQuantityInput`, `initial_hedge_qty`, `round_qty` | AST scan | **Missing** for F1 — `test_modular_matches_legacy_*` only |
| **Partial TP F2** | `src/hlm/strategy/partial_tp/` | `PartialTpQuantityInput`, 25% of Q0 | AST scan | **Missing** — wrapper-only compare |
| **Re-Hedge F4 + dynamic** | `src/hlm/strategy/rehedge/` | F4 + `InitialRehedgeQtyInput` / `RequiredRehedgeQtyInput` | AST scan | **Partial** — scenario tables + live wrapper parity; **no frozen F4 JSON** |
| **Close Rest** | `src/hlm/strategy/close_rest/` | offset parse, trigger matrix, eligibility qty | AST scan | **Yes** — `fixtures/close_rest_baseline_599d08ef.json` + git note on offset module |
| **Entry** | `src/hlm/strategy/entry/` | qty, limit tick, validation | AST scan | **Yes** — `fixtures/entry_baseline_599d08ef.json` (inline `599d08ef` semantics) |
| **Emergency G1** | `src/hlm/strategy/hedge/` (G1) | `EmergencyHedgeQtyInput`, `max(0,L−S)` + `round_qty` | AST scan | **Yes** — `fixtures/emergency_hedge_g1_baseline_599d08ef.json` |

**Shared rounding authority:** `round_qty` / `DEFAULT_QTY_QUANTIZE` live only in `strategy/hedge/calculator.py`. `partial_tp`, `rehedge`, `close_rest`, and `entry` import it — **intentional single authority**, not duplicate formulas.

**Cross-strategy dependency note (Informational):** All non-hedge calculators depend on `hlm.strategy.hedge.calculator.round_qty`. Acceptable for Phase 1; Phase 2+ may introduce `hlm.strategy.numerics` if dependency rules tighten.

---

## 4. Independent equivalence coverage

### 4.1 Sufficient independent evidence (not wrapper-only)

| Calculator | Mechanism |
|------------|-----------|
| Close Rest | Frozen JSON vectors + trigger matrix parametrized tests |
| Entry | Fixture self-consistency + matrix for limit prices |
| G1 | Fixture parametrized tests |

### 4.2 Wrapper-only or co-dependent tests (insufficient alone)

| Test | Issue |
|------|--------|
| `test_break_even_calculator.py::test_modular_matches_legacy_scenario_a_decimal` | `hlm_combined_be_v1` **re-exports modular** (`from hlm.strategy.break_even import ...`) |
| `test_hedge_calculator.py::test_modular_matches_legacy_initial_hedge_and_round_qty` | `hlm_hedge_targets_v1` delegates to modular |
| `test_partial_tp_calculator.py::test_modular_matches_legacy_partial_close_25` | Same bridge pattern |
| `test_rehedge_calculator.py::test_modular_matches_legacy_re_hedge_target_qty` | Same bridge pattern |
| `test_hedge_calculator.py::test_modular_g1_matches_legacy_bridge` | G1 bridge calls same modular (fixture test is primary) |

### 4.3 Missing independent baseline fixtures (recommended additions)

| Calculator | Suggested artifact |
|------------|-------------------|
| Break-even | `tests/hlm_v2/fixtures/break_even_baseline_599d08ef.json` from reference commit function bodies |
| Hedge F1 | `hedge_f1_baseline_599d08ef.json` (Q0, step → qty) |
| Partial TP F2 | `partial_tp_f2_baseline_599d08ef.json` |
| Re-Hedge F4 | `rehedge_f4_baseline_599d08ef.json` + dynamic qty vectors from `599d08ef` `hlm_live_rehedge_qty_v1` math paths |

Legacy regression modules (P5A BE, matrix auto v2, dynamic rehedge, close rest offset) provide **integration** confidence but are not substitutes for frozen unit vectors.

---

## 5. Architecture enforcement weaknesses

**Current implementation:** `src/hlm/architecture/dependencies.py` — `validate_src_hlm_dependencies` uses **regex** on:

- `from research_charts.(hlm_\w+) import`
- `import research_charts.(hlm_\w+)`

Layer rules apply only to **legacy** `research_charts` imports in `src/hlm`. Tests: `test_architecture_contracts.py`, mutual-import baseline JSON, persistence writer inventory.

### 5.1 Gaps (reproduced by inspection)

| Gap | Severity | Notes |
|-----|----------|-------|
| No parse of `from hlm.*` / relative `from .` / `from ..` | **High** | Strategy cross-imports (`entry` → `hedge`) unvalidated |
| Import aliases (`import x as y`) | **High** | Not analyzed |
| Imports inside functions / `TYPE_CHECKING` | **Medium** | Not analyzed (models use TYPE_CHECKING only in legacy bridges) |
| Dynamic imports (`importlib`, computed strings) | **High** | Not analyzed |
| V2 calculator purity vs execution/persistence | **High** | Only per-test AST in `tests/hlm_v2/test_*_calculator.py`, not centralized |
| Circular **internal** `src/hlm` cycles | **Medium** | Not tracked (only legacy mutual pairs) |
| `strategy/*` → `core/state_machine` prohibition | **High** | Not in validator |

**Current state:** `validate_src_hlm_dependencies(_PKG)` returns **[]** — passes, but coverage is **narrow**.

### 5.2 Proposed AST-based enforcement model (design only — not implemented)

1. **Module graph builder**  
   - Walk `src/hlm/**/*.py` with `ast.parse`.  
   - Resolve imports: absolute `hlm.*`, relative segments, `importlib` string literals (constant-fold only).  
   - Record `Import`, `ImportFrom`, function-scoped imports.

2. **Layer assignment**  
   - Map module path → layer enum: `models`, `commands`, `events`, `state_machine`, `trading_manager`, `strategy/<name>`, `observability`, `architecture`, `execution` (future).  
   - Strategy calculators: **forbidden** edges to `execution`, `persistence`, `research_charts`, `dashboard`, stdlib network (`socket`, `urllib`, `http`), `pathlib` read (except tests).

3. **Rules engine**  
   - Emit `ArchitectureViolation(rule_id, source, target, lineno)`.  
   - Allowlists for bridge modules (`facade.py`, `coordinator_facade.py`) loaded from YAML mirroring `component_map.yaml`.

4. **CI entrypoint**  
   - `python -m hlm.architecture.import_graph validate` (future) invoked from `tests/hlm_v2/test_architecture_contracts.py`.

### 5.3 Positive / negative test cases (for future implementation)

| Case | Expectation |
|------|-------------|
| `strategy/hedge/calculator.py` imports only stdlib | **Pass** |
| Hypothetical `strategy/entry/calculator.py` adds `from hlm.persistence import ...` | **Fail** `RULE_STRATEGY_NO_PERSISTENCE` |
| `core/models/session.py` imports `research_charts` | **Fail** |
| `state_machine/facade.py` imports allowlisted `hlm_central_state_snapshot_v1` | **Pass** |
| `facade.py` imports `hlm_live_real_execution_v1` | **Fail** |
| `def f(): import research_charts.hlm_x` inside calculator | **Fail** |
| `from hlm.strategy.hedge import round_qty` in `partial_tp` | **Pass** (documented shared numerics) |
| `strategy/rehedge` imports `strategy/partial_tp` | **Policy decision** — allow or forbid via matrix |

---

## 6. Observability reliability audit

**Scope:** `src/hlm/observability/*` + `tests/hlm_v2/test_observability.py`.  
**Canonical execution audit:** `execution_trace.py` documents **no duplicate** emission; legacy `hlm_execution_trace_v1.py` remains authoritative — **Informational: preserved.**

### 6.1 Reproduced defects

| ID | Behavior | Evidence | Severity |
|----|----------|----------|----------|
| OBS-01 | `configure_observability(force=True)` **does not stop** prior `QueueListener` | After two `force=True` calls: `queue_listener_start_count=2`, **first listener thread still alive** | **High** |
| OBS-02 | Each `configure_observability` calls `atexit.register(shutdown_observability)` | `atexit._ncallbacks()`: 1 → 2 → 3 after two forced configures | **High** |
| OBS-03 | Root `hlm` logger handlers cleared on reconfigure; old file handlers from previous listener may remain attached to **stopped-but-leaked** listener | By inspection of OBS-01 + `handlers.clear()` only on root | **Medium** |

### 6.2 Hypotheses (not fully reproduced in isolation)

| ID | Concern | Status |
|----|---------|--------|
| OBS-H1 | Shutdown sentinel dropped when bounded queue drops records | **Hypothesis** — drops occur on `put_nowait` for normal records; sentinel uses same path — risk under sustained overload |
| OBS-H2 | Duplicate log lines to multiple files | **Low risk** — single `QueueHandler` on `hlm` root; component file handlers filtered |
| OBS-H3 | Correlation context on async tasks | **Partial** — thread isolation tested; asyncio not covered |

### 6.3 Behaviors verified by existing / audit tests

| Behavior | Result |
|----------|--------|
| Structured JSON redaction | PASS (`api_key` → `[REDACTED]`) |
| Component file routing | PASS |
| Thread-local correlation | PASS |
| Bounded queue overflow counter | PASS (`record_dropped_events`) |
| Rotation | PASS |
| Calculator inputs not mutated by emit | PASS |
| Emit failure swallowed | PASS |
| Prohibited imports in observability package | PASS (AST) |

### 6.4 Production log location and rotation

- Default root: `tempfile` / `HLM_OBSERVABILITY_LOG_ROOT` (see `config.default_log_root`).
- Rotation: `HLM_OBSERVABILITY_ROTATE_BYTES` / `HLM_OBSERVABILITY_ROTATE_BACKUPS` (defaults 16 MiB, 8 backups).
- Logs are **gitignored** (`*.log`); not committed.

---

## 7. Logging performance measurements

Isolated audit run (`PYTHONPATH=src`, files enabled, queue max 32 default from test env):

| Workload | Result |
|----------|--------|
| 500 × `emit_structured_event` (synchronous enqueue) | **~5.9 ms** total (~0.012 ms/event) |
| 200 × emit (existing test bound) | **< 3000 ms** (CI guard in `test_logging_overhead_bounded`) |

**Classification:** **Informational** — enqueue is cheap; leaked listeners dominate risk under reload, not CPU per event.

---

## 8. Shared calculation utilities inventory

| Utility | Authoritative location | Duplicates / parallels |
|---------|------------------------|-------------------------|
| Decimal coercion `_to_decimal` / `_q` | Copied in `hedge`, `partial_tp`, `rehedge`, `close_rest` | **4× duplicate** (same pattern) |
| `round_qty` (qty step, ROUND_DOWN) | `strategy/hedge/calculator.py` | Legacy re-export only |
| Price tick round (ROUND_HALF_UP) | `entry/calculator.py`, `close_rest/calculator.py` | **2× duplicate** — same formula; intentional shared semantics |
| `format_entry_order_qty` | `entry/calculator.py` | `format(qty, "f")` — no shared qty format helper |
| Break-even price math | `break_even/calculator.py` | Separate domain (fees, funding) |

**Evaluation:** A future `hlm.strategy.numerics` (or `hlm.common.decimal_utils`) could own `_to_decimal`, `round_qty`, and tick rounding **only after** frozen fixtures prove equivalence. **Do not merge** tick vs qty rounding — different semantics and call sites.

**Dependency graph (strategy):** `partial_tp`, `rehedge`, `close_rest`, `entry` → `hedge.round_qty` only.

---

## 9. Repository hygiene findings

### 9.1 Policy implementation status (`CODE_HYGIENE.md`)

| Policy element | Implemented? |
|----------------|--------------|
| Single authority / inventory | **Yes** — `LEGACY_RETIREMENT_INVENTORY.md`, migration map |
| Automated dependency direction (partial) | **Yes** — regex legacy scan |
| Package README sections | **Yes** — `test_package_structure.py` |
| Equivalence tests | **Partial** — see §4 |
| Hygiene tooling (ruff orphans, etc.) | **Documented as manual** — not fully automated |

### 9.2 Artifacts since `599d08ef`

| Finding | Severity | Detail |
|---------|----------|--------|
| TG21/TG23 checkpoint **session / ledger JSON** committed | **Medium** | Under `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V1_TG21_*` / `TG23_*` — used as SM read-only fixture in tests; may contain operational metadata |
| Untracked TG `post_recovery/` trees | **Low** | ~160–224 KiB per checkpoint dir; should be tracked or gitignored with policy |
| Test fixtures with synthetic secrets | **Informational** | Only in `test_observability.py` |
| No large (>100 KiB) new source blobs in diff | **Pass** | — |
| `.gitignore` covers logs, `*secret*.yaml`, live_bots | **Pass** | — |

### 9.3 Safe cleanup and retention plan (proposal only)

1. Add `docs/hlm_v2/CHECKPOINT_ARTIFACT_POLICY.md` — define what may be committed (redacted state snapshots vs live session exports).
2. Track or archive untracked `post_recovery/` with operator sign-off; **do not delete** without backup tag.
3. Scrub/redact session JSON in checkpoints if keys/tokens ever present (scan with secret linter before commit).
4. Keep TG21/TG23 evidence read-only for SM tests until synthetic minimal fixtures exist.

---

## 10. Complete regression results

### 10.1 V2 suite

```
tests/hlm_v2/ — 93 passed in ~0.66s
```

### 10.2 Mandatory legacy gates (audit run)

| Gate | Result |
|------|--------|
| `test_hlm_prepare_entry_qty_sync_v1` + verified hedge create + auto v2 matrix + P5A BE + close rest offset + dynamic rehedge | **62 passed** |
| `test_emergency_hedge_gap_only` (in matrix) | Included in above |
| P5 same-tick **isolated** | **1 passed** |
| P5 enforcement **full module** | **1 failed** (same test passes isolated) — **LEG-REG-P5-01** |
| P3 full module | **4 failed, 5 passed** — **LEG-REG-P3-01–04** |
| Partial TP reuse full module | **4 failed, 6 passed** — **LEG-REG-PTP-01–04** |
| P1HC entry-only `ready_for_start` | **2 failed** — **LEG-REG-P1HC-01/02** |

**No new failures** beyond the eleven documented in `KNOWN_LEGACY_REGRESSION_BASELINE.md`.

### 10.3 Test-order / reproducibility

| Suite | Individual run | Full module | Classification |
|-------|----------------|-------------|----------------|
| P5 `test_isolated_tick_partial_tp_then_rehedge_same_tick` | PASS | FAIL when collected with file | **Test-order / collection** (documented) |
| P1HC `ready_for_start` | FAIL | FAIL | **Pre-existing logic** — not order flake |
| P3 / PTP | FAIL | FAIL | **Stable on reference** |

---

## 11. Legacy retirement status (summary)

Full inventory: `docs/hlm_v2/LEGACY_RETIREMENT_INVENTORY.md`. Bridges **not removed** in this audit.

| Bridge | Modular authority | Remaining legacy-owned work | Retirement prerequisite |
|--------|-------------------|----------------------------|-------------------------|
| `hlm_combined_be_v1` | `strategy/break_even` | Type adapters, `_FC` re-export | Caller import migration |
| `hlm_hedge_targets_v1` | hedge / partial_tp / rehedge | **`hedge_ratio_pct`, `is_hedge_locked_100`, `targets_snapshot`** | Move snapshot helpers; zero re-export callers |
| `hlm_live_rehedge_qty_v1` | `strategy/rehedge` | Pending TP / open-order aggregation | Phase 2+ orchestration |
| `hlm_live_close_rest_offset_v1` | `strategy/close_rest` | Chart/preview instrument resolution | Boundary stays orchestration |
| `hlm_live_close_rest_execution_v1` | partial | Full execution path | Phase 2 execution port |
| `hlm_live_qty_state_v1` / entry prepare | `strategy/entry` | Full `resolve_action_qty` | Phase 2 |
| SM / coordinator facades | legacy snapshot / coordinator | Full extraction | Phase 2 core |

**Duplicate responsibilities:** DUP-001–007 marked **resolved** (modular authoritative). No new duplicate formula bodies identified beyond duplicated `_to_decimal` helpers (hygiene, not dual authority).

---

## 12. Prioritized corrective actions (implementation requires operator approval)

| Prio | ID | Action | Severity |
|------|-----|--------|----------|
| P0 | OBS-01/02 | Stop previous `QueueListener` on `force=True`; register `atexit` once | **High** |
| P1 | EQ-01 | Add independent `599d08ef` JSON fixtures for BE, F1, F2, F4 | **Medium** |
| P1 | ARCH-01 | AST import-graph validator per §5.2 | **High** |
| P2 | HYG-01 | Checkpoint session JSON policy + untracked TG dirs | **Medium** |
| P2 | TAG-01 | Tag naming SOP (UTC vs local); dev tag on functional commit | **Low** |
| P3 | NUM-01 | Optional shared numerics package after fixture proof | **Low** |

**Explicitly out of scope for corrective batch:** Fixing LEG-REG-P3/PTP/P1HC/P5 without dedicated RCA tasks.

---

## 13. Proposed Phase 2 migration readiness criteria

Phase 2 (runtime / coordinator / execution port migration) may start only when **all** are true:

1. **Observability:** OBS-01 and OBS-02 fixed with regression tests (reconfigure idempotent; single listener; single atexit hook).
2. **Architecture:** AST validator enforced in CI with zero violations on `src/hlm`; bridge allowlists versioned.
3. **Equivalence:** Independent baseline fixtures exist for **every** extracted calculator; wrapper-only tests demoted to secondary.
4. **Regression:** V2 suite green; mandatory legacy gates green **except** documented inventory (no growth without evidence update).
5. **Inventory:** Target Phase 2 rows (LEG-005, LEG-006, …) have caller maps and cutover commits planned.
6. **Checkpoint:** Operator-signed Phase 2 kickoff doc; recovery tag on known-good SHA.
7. **Production:** Exchange flat; no parallel REAL arming; pool freeze unchanged.

---

## 14. Audit deliverable and STOP

This document is the sole intended commit for Phase 1d. **STOP** — await explicit operator approval before any corrective implementation or Phase 2 work.

**Audit documentation commit:** `c371fbdd` (pushed to `origin/feature/hlm-modular-v2-v1`).

**Remaining blockers for Phase 2:** §12 P1+ (equivalence, AST architecture); observability P0 addressed in **Phase 1e.1** (`85666c7f` baseline → 1e.1 functional commit).

---

## Appendix A — Phase 1e.1 observability hardening status (post-audit)

| Finding | Phase 1d | Phase 1e.1 |
|---------|----------|------------|
| OBS-01 listener leak on `force=True` | Reproduced | **Corrected** — `_stop_listener_unlocked()` before reconfigure; `test_repeated_force_reconfigure_single_listener_thread` |
| OBS-02 `atexit` accumulation | Reproduced | **Corrected** — `_register_atexit_once()`; `test_atexit_does_not_accumulate_on_reconfigure` |
| OBS-03 handler / FD lifecycle | Suspected | **Corrected** — explicit handler `flush`/`close`; `test_handler_closure_drops_fd_growth` |
| OBS-H1 sentinel on full queue | Hypothesis | **Addressed** — `_BoundedQueue` delegate + `_admit_shutdown_sentinel` (bounded blocking put) |
| Canonical execution audit | Preserved | `execution_trace.py` unchanged — no duplicate JSONL |

## Appendix B — Phase 1e.2 AST architecture enforcement (post-audit)

| Finding | Phase 1d | Phase 1e.2 |
|---------|----------|------------|
| ARCH-01 regex-only legacy import scan | High gap (missed nested facade imports) | **Implemented** — `import_analysis.py`, `import_graph.py`, `policy.py`; 14 fixture regression tests |
| Nested `research_charts` in bridges | Unenforced at runtime | **Enforced** with explicit `LEGACY_BRIDGE_EXCEPTIONS` (LEG-003 / LEG-004) |
| Calculator / layer / cycle rules | Manual tests only | **Automated** — `RULE_CALCULATOR_PURITY`, `RULE_LAYER_UPWARD`, `RULE_*_CYCLE` |
| Metrics | Legacy mutual-import baseline only | **`v2_import_graph_snapshot.json`** (additive; `architecture_metrics_baseline.json` unchanged) |

## Appendix C — Phase 1e.3 independent calculator equivalence (EQ-01)

| Finding | Phase 1d | Phase 1e.3 |
|---------|----------|------------|
| EQ-01 independent `599d08ef` fixtures | Missing for BE/F1/F2/F4 | **Closed** — oracle subprocess + JSON fixtures; `test_independent_baseline_equivalence.py` |
| Wrapper-only equivalence | Primary | **Demoted** — legacy bridge tests supplementary |
| Close Rest / Entry / G1 fixtures | Partial / manual | **Schema + oracle reproduction** (G1/F1/F2/F4/BE/dynamic regenerated) |