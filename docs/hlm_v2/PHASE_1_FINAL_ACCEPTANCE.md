# HLM Modular V2 — Phase 1 final foundation acceptance (1e.5)

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Acceptance baseline (pre-1e.5):** `747a3f4db40434ac33449d290838ba24e17c5276`  
**Acceptance documentation commit:** `936138caf04e0f0dec5b977d957e0b217d390671`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Acceptance run UTC:** 2026-12-13 (local +3)  
**Verifier:** Integrated automated gates + documented inventory (not personally REAL verified)

---

## 1. Executive verdict

### `HLM_MODULAR_V2_PHASE1_FOUNDATION_CONDITIONALLY_ACCEPTED`

Phase 1 **foundation scope** (modular strategy calculators, observability infrastructure, AST architecture enforcement, repository protection, documentation, and V2 test corpus) is **development-verified** and **internally consistent** at `747a3f4d`.

**Conditions** (mandatory before treating Phase 1 as unconditionally closed or starting Phase 2):

| Condition | Rationale |
|-----------|-----------|
| Eleven **documented legacy regressions** remain | Same classification as `KNOWN_LEGACY_REGRESSION_BASELINE.md`; not introduced by Phase 1 calculators |
| **Full-file P5** collection fails **LEG-REG-P5-01** | Isolated same-tick gate **passes** (binding coordinator gate) |
| **P1HC entry-only** `ready_for_start` failures | Pre-existing orchestration/preview gate; **Phase 2 readiness** concern for entry-only LIVE paths — not calculator math |
| **Phase 2 runtime migration** | Explicitly **not approved** by operator |
| **No personal REAL verification** | Browser/REAL execution not re-run in this acceptance |
| **Entry subprocess oracle** | Not exhaustively isolated (fixture + `git show` provenance + component tests); Close Rest trigger/parse **oracle-complete** within frozen vectors |

---

## 2. Git and baseline verification

| Check | Result |
|-------|--------|
| Canonical V2 preflight (`hlm_canonical_development_preflight_v1.py dev`) | **PASS** |
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| Branch | `feature/hlm-modular-v2-v1` |
| `HEAD` | `747a3f4d` |
| `origin/feature/hlm-modular-v2-v1` | `747a3f4d` (in sync) |
| `599d08ef` ancestor of `HEAD` | **Yes** |
| Untracked (non-blocking) | `HLM_V1_TG23_.../CHECKPOINT.md` only |

### Phase 1 functional lineage (since `599d08ef`, selected)

| Phase | Representative commit |
|-------|------------------------|
| 1a layout + contracts | `759bfd02` |
| 1b.1 break-even | `169eb645` |
| 1b.2 hedge F1 | `8621596b` |
| 1b.3 partial TP F2 | `71a6a552` |
| 1b.4 re-hedge | `e0b8df58` |
| 1b.5 close rest | `e80bbe7a` |
| 1b.6 entry | `7b0aeaa0` |
| 1b.7 emergency G1 | `85666c7f` |
| 1c observability | `a697fa15` |
| 1d audit doc | `c371fbdd` |
| 1e.1 observability hardening | `5d62c983` |
| 1e.2 AST architecture | `55a292e2` |
| 1e.3 independent equivalence | `5f97f431` |
| 1e.4 repository hygiene | `747a3f4d` |

**Diff vs `599d08ef` (foundation scope):** ~147 paths under `src/hlm`, `tests/hlm_v2`, `docs/hlm_v2`, hooks, hygiene tool — ~9.4k insertions (no forced rewrite of functional reference).

### Recovery tags — timestamp inconsistencies (documented, not rewritten)

| Tag | Points to | Note |
|-----|-----------|------|
| `recovery-pre-hlm-modular-v2-phase1e4-repository-hygiene-20261213T210500Z` | `5f97f431` | Pre-tag suffix **210500Z** |
| `recovery-hlm-modular-v2-phase1e4-repository-hygiene-dev-verified-20261213T210225Z` | `747a3f4d` | Dev tag suffix **210225Z** (earlier wall clock than pre-tag name) |
| `recovery-hlm-modular-v2-phase1-foundation-accepted-dev-verified-20261213T210557ZZ` | `936138ca` | **Typo:** double `Z` suffix from `date -u …Z` + literal `Z` in tag template |
| `recovery-pre-hlm-modular-v2-phase1e3-independent-calculator-equivalence-20261213T205814Z` | `55a292e2` | Pre @ 1e.2 HEAD |
| `recovery-hlm-modular-v2-phase1e3-...-dev-verified-20261213T205814Z` | `5f97f431` | Aligned pair |

Tags are **immutable**; future tags should use a single UTC source (`date -u`) for pre and post pairs.

---

## 3. Calculator acceptance (seven responsibilities)

| Calculator | Authority | Purity / I/O | Equivalence evidence |
|------------|-----------|--------------|----------------------|
| Dynamic break-even | `src/hlm/strategy/break_even/` | No I/O; no authorization | Oracle fixtures + `test_independent_baseline_equivalence` + P5A legacy |
| Hedge F1 | `src/hlm/strategy/hedge/` | Same | Oracle F1 fixture + component tests |
| Partial TP F2 | `src/hlm/strategy/partial_tp/` | Same; uses **Q0** not hedge qty | Oracle F2 + matrix/legacy |
| Re-Hedge F4 + dynamic | `src/hlm/strategy/rehedge/` | Same | Oracle F4 + dynamic fixture + `test_hlm_dynamic_rehedge_v1` |
| Close Rest | `src/hlm/strategy/close_rest/` | Same | Frozen fixture + **subprocess oracle** (trigger matrix + parse) + offset legacy suite |
| Entry | `src/hlm/strategy/entry/` | Same | `entry_baseline_599d08ef.json` + `test_entry_calculator` + `git show` qty_state provenance |
| Emergency G1 | `src/hlm/strategy/hedge/` (`emergency_hedge_qty`) | Same | Oracle G1 fixture + auto matrix gap test |

**Bridges:** All listed modules remain `extracted_bridge` per `LEGACY_RETIREMENT_INVENTORY.md` with documented retirement criteria.

**Discrepancies:** None unexplained within tested vectors at this acceptance run.

---

## 4. Independent equivalence coverage (not exhaustive)

| Source | Oracle subprocess | Vectors (approx.) |
|--------|-------------------|-------------------|
| F1 / F2 / F4 / G1 / BE / dynamic | Yes | 25 core + subprocess repro tests |
| Close Rest trigger + parse | Yes (1e.5) | 7 triggers + 1 parse |
| Close Rest qty / eligibility | Frozen 1b.5 + modular tests | Fixture rows |
| Entry long-open / limit | Fixture-aligned | 4+ matrix rows |

Coverage is **bounded by fixtures and listed tests** — not a claim of full input-space proof.

---

## 5. Observability acceptance

| Requirement | Status |
|-------------|--------|
| Structured schema (`StructuredLogEvent`) | Implemented `src/hlm/observability/` |
| Component routing + `ComponentId` | Implemented |
| Correlation context | Implemented; omitted fields not fabricated |
| Trade generation in context | Supported |
| Credential redaction policy | Documented; calculators remain log-free |
| Rotation + queue + drop counter | Implemented |
| Repeated `configure` / listener lifecycle | **1e.1 hardened** — tests pass |
| `atexit` single registration | **1e.1** |
| Handler FD cleanup | **1e.1** |
| Full-queue shutdown sentinel | **1e.1** addressed |
| Canonical execution audit | **Preserved** — `hlm_execution_trace_v1` unchanged |

**Limitations:** Sustained multi-threaded logging under extreme load is benchmarked only in isolation; blocked handlers on shared disks not production-profiled. **Runtime wiring** to every legacy path is **not** complete — infrastructure exists; boundary integration is Phase 2+ per component README checklists.

**Tests:** `test_observability.py` + `test_observability_lifecycle.py` — **24 passed** (not slow).

---

## 6. Architecture acceptance

| Metric (@ `v2_import_graph_snapshot.json`) | Value |
|--------------------------------------------|-------|
| V2 modules | 47 |
| Internal `hlm.*` edges | 59 |
| Cross-component edges | 7 |
| Legacy import edges | 6 (all allowlisted) |
| Module cycles | 0 |
| Component cycles | 0 |
| Policy violations | 0 |
| Unresolved dynamic imports | 0 |

**Tests:** `test_architecture_import_graph.py` (14), `test_architecture_contracts.py` — negative fixtures **reject** violations.

**Baseline:** `architecture_metrics_baseline.json` @ `599d08ef` preserved; V2 snapshot is additive.

---

## 7. Repository protection acceptance

| Check | Result |
|-------|--------|
| `.gitignore` post_recovery / logs | Verified `git check-ignore` |
| `core.hooksPath` | `.githooks` (this worktree) |
| Pre-commit canonical guard | Present |
| Pre-commit hygiene staged scan | Present |
| Synthetic secret test | Blocks production paths; **exempt:** `test_repository_hygiene_protection.py` only |
| Oversized staged blob | Blocked >256 KiB (512 KiB recovery allowlist prefixes) |
| Legitimate fixtures/docs | Accepted in tests |

**Gaps:** No CI enforcement yet (local hooks only); `--no-verify` bypass; recovery allowlist permits **three** checkpoint prefixes for session JSON — new runtime JSON elsewhere still blocked; large **already-tracked** `results/` blobs unaffected by hook.

---

## 8. Complete regression results (acceptance run)

| Gate | Result | Notes |
|------|--------|-------|
| `tests/hlm_v2/` | **155 passed** | Includes hygiene + oracle close rest (1e.5) |
| Mandatory legacy bundle (6 modules) | **62 passed** | With and without `src` on `PYTHONPATH` |
| P5 isolated same-tick | **1 passed** | Binding |
| P5 full module | **1 failed**, 6 passed | LEG-REG-P5-01 — **pre-existing**, test-order |
| P3 full (`test_hlm_live_p3_v1`) | **4 failed**, 5 passed | LEG-REG-P3-01–04 — **pre-existing** |
| Partial TP reuse full | **4 failed**, 6 passed | LEG-REG-PTP-01–04 — **pre-existing** |
| P1HC entry-only | **2 failed** | LEG-REG-P1HC-01/02 — **pre-existing** |
| Observability lifecycle | **24 passed** | |
| Architecture import graph | **14 passed** | |
| Repository hygiene fixtures | **12 passed** | |

**New regressions:** **None** attributed to Phase 1 foundation commits at this HEAD.

---

## 9. Remaining legacy defects

| Class | Count | Phase 2 readiness |
|-------|-------|-------------------|
| P3 preview/prepare integration | 4 | Orchestration / preview — blocker for **P3-parity** releases |
| Partial TP reuse rule strings | 4 | Documentation/test expectation drift on reference |
| P5 full-module collection | 1 | **Not** execution safety — isolated gate passes |
| P1HC `ready_for_start` | 2 | **Readiness blocker** for entry-only start without hedge lines |

None implicate modular calculator formulas in mandatory bundle scope.

---

## 10. Remaining technical limitations

- Legacy bridges and dual import paths until Phase 2+ cutover.
- State machine / coordinator facades still delegate to legacy modules (LEG-003/004).
- TG21/TG23 `post_recovery/` untracked (~188 KiB) — external archive candidate.
- Entry baseline without full `599d08ef` `resolve_action_qty` subprocess oracle.
- Observability not wired on all runtime boundaries.

---

## 11. Legacy retirement status

Seven strategy areas: **`extracted_bridge`** — modular authoritative for math; legacy retains orchestration, preview resolution, and aggregation where documented.

Phase 2 targets (not started): coordinator, execution egress, persistence, preview, full SM/trading manager.

See `LEGACY_RETIREMENT_INVENTORY.md` and `MIGRATION_MAP.md`.

---

## 12. Prioritized remaining blockers

1. **Operator approval** for Phase 2 kickoff.
2. **P1HC / entry-only LIVE readiness** RCA (or scoped expectation update) before production entry-only integration.
3. **P3 parity** (four failures) before claiming preview/P3 integration readiness.
4. **CI hook parity** (optional) — run hygiene + V2 suite on push.
5. **External archive** policy execution for `post_recovery/` (no Git deletion required).
6. **Personal REAL verification** — separate from this development acceptance.

---

## 13. Recommended Phase 2 migration sequence

Dependency-aware order (each step: modular package + equivalence + legacy gate + inventory update):

| Order | Component | Legacy owner | Target V2 path | Smallest first slice |
|-------|-----------|--------------|----------------|----------------------|
| 1 | **Exchange REST read adapter** | `hlm_live_exchange_snapshot_v1`, instrument precision | `src/hlm/execution/` or `src/hlm/adapters/exchange_rest/` | Public read-only: instrument meta + positions REST — **no writes** |
| 2 | Public WebSocket adapter | WS ingest modules | `src/hlm/adapters/exchange_ws_public/` | Ticker/book feed parse only |
| 3 | Private WebSocket adapter | Account WS | `src/hlm/adapters/exchange_ws_private/` | Read-only order/position events |
| 4 | Exchange order interfaces | Order plan / REST order helpers | `src/hlm/execution/orders/` | Typed order intent DTOs + mock port |
| 5 | Central execution + safety | `hlm_live_real_execution_v1` | `src/hlm/execution/` | Single write port behind existing guards |
| 6 | Position authority | P2A/B/C modules | `src/hlm/safety/` + execution | Reuse regression P2 suite |
| 7 | Reconciliation | REST reconcile modules | `src/hlm/execution/reconcile/` | Read + compare only |
| 8 | Accounting | Ledger modules | `src/hlm/accounting/` | After reconcile contract frozen |
| 9 | Persistence | `hlm_live_real_store_v1` | `src/hlm/persistence/` | Writer inventory unchanged |
| 10 | State machine | `hlm_central_state_snapshot_v1` | `src/hlm/core/state_machine/` | S0–S10 extraction with TG fixtures |
| 11 | Trading manager | `hlm_trade_coordinator_v1` | `src/hlm/core/trading_manager/` | P5 isolated gate per change |
| 12 | Chart / preview | preview sync modules | `src/hlm/preview/` | Last — session write retirement |

**Recommended first Phase 2 component:** **Read-only REST exchange snapshot port** (instrument + positions), mock-backed tests, zero LIVE writes — unlocks precision rounding tests without network in CI.

Per-component gates: `tests/hlm_v2/`, mandatory 62-test bundle, P5 isolated, architecture AST, hygiene hook, documented legacy inventory unchanged unless evidenced.

---

## STOP

Phase 1 foundation acceptance complete. **Await explicit operator approval before Phase 2 implementation.**

**Foundation acceptance tag:** `recovery-hlm-modular-v2-phase1-foundation-accepted-dev-verified-20261213T210557ZZ` → `936138ca`  
**Pre-tag (1e.5):** `recovery-pre-hlm-modular-v2-phase1e5-final-foundation-acceptance-20261213T211200Z` → `747a3f4d`

---

## 14. Phase 1g.6 — Final runtime migration readiness addendum

**Checkpoint HEAD:** `75904ac2eeb7ae690dbcf7b018c7505e5f6e8df4`  
**Prior 1g.5 tag:** `recovery-hlm-modular-v2-phase1g5-ptp-legacy-regression-20261213T2129Z` → `75904ac2` (remote verified)  
**Legacy inventory verdict:** `HLM_MODULAR_V2_KNOWN_LEGACY_REGRESSIONS_RESOLVED` (12/12 documented failures cleared @ 1g.5)  
**Run UTC:** 2026-12-13 (integrated gate, no live network, no REAL arming)

### 14.1 Canonical preflight (@ `75904ac2`)

| Check | Result |
|-------|--------|
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| Branch | `feature/hlm-modular-v2-v1` |
| `HEAD` == `origin/feature/hlm-modular-v2-v1` | **Yes** — `75904ac2` |
| Canonical dev preflight | **PASS** |
| `599d08ef` ancestor of `HEAD` | **Yes** |
| `core.hooksPath` | `.githooks` — canonical guard + hygiene staged scan present |
| Untracked (preserved) | `HLM_V1_TG23_CANONICAL_HISTORICAL_RETIREMENT_20261212/CHECKPOINT.md` only |

### 14.2 Integrated regression gate (all PASS)

| Run | Count | Result | Overlap note |
|-----|-------|--------|--------------|
| `tests/hlm_v2/` | **155** | **155 passed** | Superset gate (includes arch, observability, hygiene, oracles) |
| Mandatory legacy bundle (+ `src` on `PYTHONPATH`) | **62** | **62 passed** | Disjoint from P3/P1HC/P5/PTP modules |
| Mandatory legacy bundle (no `src` on `PYTHONPATH`) | **62** | **62 passed** | Same 62 tests, import-path isolation |
| P3 `test_hlm_live_p3_v1.py` | **10** | **10 passed** | LEG-REG-P3-01–04 remain resolved |
| P1HC `test_hlm_p1hc_entry_only_preparation_v1.py` | **9** | **9 passed** | LEG-REG-P1HC-01/02/FH-01 remain resolved |
| P5 `test_hlm_trade_coordinator_p5_enforcement_v1.py` | **7** | **7 passed** | LEG-REG-P5-01 remain resolved |
| Partial TP `test_hlm_partial_tp_reuse_v1.py` | **12** | **12 passed** | LEG-REG-PTP-01–04 remain resolved |
| Four legacy modules one process | **38** | **38 passed** | = P3+P1HC+P5+PTP (no duplicate cases) |
| Legacy 62 + PTP one process | **74** | **74 passed** | = 62 + 12 (no overlap) |
| TG21 lifecycle + worker hedge-link | **11** | **11 passed** | Dashboard regression (not in mandatory 62) |
| Arch + observability lifecycle + hygiene subset | **40** | **40 passed** | **⊂** V2 155 (re-run for combined-process confidence) |

**Unique test nodes exercised (non-overlapping estimate):** **155** (V2) + **62** (mandatory bundle) + **38** (P3/P1HC/P5/PTP) + **11** (TG21/worker) ≈ **266** distinct cases. Overlapping reruns: 40 ⊆ 155; combined 38-module run duplicates individual module counts only.

**Open documented legacy failure count:** **0**.

### 14.3 Production behavior preservation (Phase 1g.1–1g.5)

| Phase | Commits | Production paths touched |
|-------|---------|--------------------------|
| 1g.1 P1HC | `6215b6a0` | **None** — `hlm_p1hc_readiness_fixture_v1.py` + P1HC tests + docs |
| 1g.2 P5 | `11dbdce2` | **None** — P5 test isolation + docs |
| 1g.3 P1HC-FH | `f242bafa` | **None** — LIVE-lane test fixture + docs |
| 1g.4 P3 | `710892f5`, `0fe5a4c0` (doc) | **None** — P3 test fixture + docs |
| 1g.5 PTP | `75904ac2` | **None** — Partial TP reuse tests + baseline docs |

**Confirmed unchanged by regression corrections:** private authentication (`private_read_status` / `assert_private_read_allowed`), START authorization, coordinator enforcement flags, SIM/LIVE lane ownership, order preparation pipelines, Partial TP eligibility (`_hedge_cycle_established`, mirrored trigger, hedge-leg qty naming), and all `src/hlm/strategy/*` calculators.

No new runtime trading behavior was introduced by Phase 1g corrections.

### 14.4 Binding Phase 2 migration verification requirements (carry forward)

Document only — **not implemented** in Phase 1g.6:

1. Explicit private authentication status at every exchange read boundary (no implicit success from readiness mocks).
2. Fail-closed handling when exchange evidence is missing or stale.
3. Session and trade-generation isolation in tests and future adapters.
4. Position Authority cache lifecycle: create, invalidate, teardown between tests and runtime slices.
5. Stale position snapshot rejection (freshness / seq / generation alignment).
6. SIM/LIVE ownership separation (`drawing_lane`, setup digest, compact order link ownership).
7. Semantic order ownership verification (`order_belongs_to_setup`, tag resolution).
8. Confirmed hedge-cycle requirements before partial-TP accounting reuse.
9. Test-order independence (authority store, preview cache, enforcement env).
10. Deterministic fake exchange fixtures (instrument bundle, positions, private-read stubs).
11. No implicit REAL authorization from mock configuration.
12. Component-level structured observability (`ComponentId`, correlation, redaction) on each new port.

### 14.5 Remaining foundation limitations (classified)

| Limitation | First read-only REST slice (2a.1) | Later runtime ownership | Production integration | Deferred maintenance |
|------------|-------------------------------------|-------------------------|------------------------|----------------------|
| Entry calculator independent subprocess oracle | Low — not in REST read scope | Medium | Medium | — |
| Observability bounded shutdown / blocked handlers | Low for new port tests | Medium | Medium | — |
| Sustained concurrent logging | Low | Low | Medium | Benchmark deferred |
| Runtime observability wiring on all legacy paths | Medium — new code must wire; legacy untouched | High | High | — |
| Static AST architecture limits (dynamic imports) | Low | Low | Low | — |
| Repository hygiene CI (local hooks only) | Low | Low | Medium | **CI parity deferred** |
| Historical tracked artifacts / large `results/` | None | Low | Low | **Archive policy** |
| Legacy `extracted_bridge` dual paths | Expected — bridge required for 2a.1 | High until cutover | High | Per `LEGACY_RETIREMENT_INVENTORY.md` |
| TG25 root cause uncertainty | Low for mock read port | Medium | **High** for REAL sign-off | Investigation open |

**Important:** Green documented legacy inventory does **not** resolve TG25 uncertainty, personal REAL verification, or production `:3000` readiness.

### 14.6 Phase 2a.1 — Read-only Exchange REST Snapshot Port (plan only)

**Scope:** Smallest independently verifiable slice — **no** order create/amend/cancel, **no** live network in CI, **no** implementation files in Phase 1g.6.

| Item | Plan |
|------|------|
| **Authoritative legacy sources** | Public: `hlm_instrument_precision_v1` (`fetch_linear_instrument_public`, `fetch_linear_last_price_public`, `get_instrument_meta`). Bundle: `hlm_live_exchange_bundle_v1.fetch_exchange_bundle`. Private positions: `hlm_bybit_readonly_v1.fetch_positions` (+ `assert_private_read_allowed`, `private_read_status`). Structured read result: `hlm_positions_read_v1` → OM `fetch_positions_read_result`. Planning DTO: `hlm_live_exchange_snapshot_v1.LiveExchangeSnapshot`. |
| **Target package** | `src/hlm/exchange/bybit/rest/` (per `TARGET_DIRECTORY_TREE.md`; README placeholder today) |
| **Contracts** | Typed request/response dataclasses: `InstrumentMeta`, `MarkPrice`, `PositionLegSnapshot`, `PositionsReadResult`, `PrivateReadAuthStatus`, `ExchangeReadError` (code, message, retCode, retryable). Preserve existing dict field names at bridge boundary initially. |
| **Authentication** | Represent `private_read_enabled`, `reason`, `order_execution_disabled` mirroring `private_read_status()`; gate private calls through injectable port (fail-closed default). |
| **Errors / unavailable** | Distinguish: gate blocked, HTTP/transport failure, `retCode != 0`, empty list, parse/normalize failure; never fabricate positions. |
| **Freshness** | Attach `fetched_at_monotonic` / optional exchange `updatedTime`; document max age for Position Authority consumers (align P2A integrity tests). |
| **Dependency direction** | `src/hlm/exchange/bybit/rest` → `src/hlm/core/models` (DTOs only); **forbidden** → `strategy/*`; legacy dashboard imports **bridge** into port until cutover. |
| **Observability** | `ComponentId.EXCHANGE_REST` (or equivalent): log read attempts, outcomes, latency, redacted auth state — no credentials in events. |
| **Tests** | Mock transport / fixture JSON; equivalence tests vs `hlm_bybit_readonly_v1._normalize_position_row` + public instrument meta samples; **no** `requests` to production API in CI. |
| **Independent baseline** | Extend `tests/hlm_v2/` with frozen vectors from `599d08ef` normalization behavior (read-only). |
| **Legacy bridge** | Thin re-export in `dashboard/research_charts/` calling V2 port behind env flag (default off) until operator cutover. |
| **Retirement** | Remove bridge when: V2 port passes equivalence suite, mandatory 62 + position-read regressions green with flag on, and migration map row updated. |

**Explicitly out of scope for 2a.1:** open orders history, wallet, fee rate, WebSocket, writes, coordinator, state machine extraction.

### 14.7 Runtime migration readiness verdict

### `HLM_MODULAR_V2_FOUNDATION_READY_FOR_READ_ONLY_RUNTIME_MIGRATION`

**Meaning:** At `75904ac2`, Phase 1 foundation plus Phase 1g legacy regression closure provide a **development-verified** base to begin **operator-approved** Phase **2a.1** — an isolated, read-only Bybit REST snapshot port under `src/hlm/exchange/bybit/rest/`, with mock-backed tests and legacy bridges.

**Does not mean:**

- Unconditional Phase 1 closure (original `HLM_MODULAR_V2_PHASE1_FOUNDATION_CONDITIONALLY_ACCEPTED` @ `936138ca` remains historically accurate for 1e.5 scope).
- Production dashboard deployment readiness or personal REAL verification.
- Approval of Phase 2 writes, private WS migration, or trading-manager extraction.
- Resolution of TG25, CI hygiene automation, or full observability wiring on legacy paths.

**Operator gate:** Explicit approval required before **any** Phase 2a.1 implementation commit.

---

## STOP (Phase 1g.6)

Migration readiness documentation complete @ Phase 1g.6 commit. **Await explicit operator approval before Phase 2a.1 implementation.**