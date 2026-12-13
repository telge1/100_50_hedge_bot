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