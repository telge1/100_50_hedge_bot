# HLM V2 — M2 complete architecture analysis (master index)

**Milestone:** `M2_COMPLETE_ARCHITECTURE_ANALYSIS_DOCUMENTED`  
**Date:** 2026-12-18  
**Protocols:** Global Master Development Protocol **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — documentation preservation only.

**Git checkpoint (this index):** commit created with annotated tag `HLM_V2_M2_COMPLETE_ARCHITECTURE_ANALYSIS_DOCUMENTED_20261218` on branch `feature/hlm-modular-v2-v1`.

**Functional status (explicit):** `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — M2 is **read-only interface and architecture analysis**, not DEV_VERIFIED, not production-ready, not operator acceptance of runtime behavior.

---

## Authority references

| Role | Reference |
|------|-----------|
| **Immutable production recovery bytes** | `b624027770272e868d131dd722fd29a9e4d2ddb8` @ `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Prior architecture audit checkpoint** | `524a489cb034c14bdcb0e59af897ddc4ee8613f0` — tag `HLM_V2_M0_M1C_ARCHITECTURE_AUDIT_COMPLETE_20261218` |
| **Canonical development** | Worktree `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`, branch `feature/hlm-modular-v2-v1` |
| **M0–M1C reports** | [PHASE_M0_MODULAR_ARCHITECTURE_READINESS_AUDIT_20261218.md](PHASE_M0_MODULAR_ARCHITECTURE_READINESS_AUDIT_20261218.md), [PHASE_M1A_CENTRAL_ARCHITECTURE_SIMPLIFICATION_ANALYSIS_20261218.md](PHASE_M1A_CENTRAL_ARCHITECTURE_SIMPLIFICATION_ANALYSIS_20261218.md), [PHASE_M1B_DATA_OWNERSHIP_MUTATION_AUTHORITY_ANALYSIS_20261218.md](PHASE_M1B_DATA_OWNERSHIP_MUTATION_AUTHORITY_ANALYSIS_20261218.md), [PHASE_M1C_LEGACY_DEPENDENCY_COMPLEXITY_REDUCTION_AUDIT_20261218.md](PHASE_M1C_LEGACY_DEPENDENCY_COMPLEXITY_REDUCTION_AUDIT_20261218.md) |
| **Preservation source** | Cursor agent transcript `1f9db94e-b7f2-49ac-b37f-7cde2ad9d03f` (M2.1–M2.9 chat deliverables) |

---

## M2 specification index (nine documents)

| Phase | Title | Document |
|-------|--------|----------|
| **M2.1** | WebSocket and REST | [PHASE_M2_1_WEBSOCKET_REST_INTERFACE_SPECIFICATION_20261218.md](PHASE_M2_1_WEBSOCKET_REST_INTERFACE_SPECIFICATION_20261218.md) |
| **M2.2** | Exchange Data Authority | [PHASE_M2_2_EXCHANGE_DATA_AUTHORITY_INTERFACE_SPECIFICATION_20261218.md](PHASE_M2_2_EXCHANGE_DATA_AUTHORITY_INTERFACE_SPECIFICATION_20261218.md) |
| **M2.3** | State Machine | [PHASE_M2_3_STATE_MACHINE_INTERFACE_SPECIFICATION_20261218.md](PHASE_M2_3_STATE_MACHINE_INTERFACE_SPECIFICATION_20261218.md) |
| **M2.4** | Trading Manager | [PHASE_M2_4_TRADING_MANAGER_DECISION_AUTHORIZATION_SPECIFICATION_20261218.md](PHASE_M2_4_TRADING_MANAGER_DECISION_AUTHORIZATION_SPECIFICATION_20261218.md) |
| **M2.5** | Trading components & business logic | [PHASE_M2_5_TRADING_COMPONENT_INTERFACE_BUSINESS_LOGIC_SPECIFICATION_20261218.md](PHASE_M2_5_TRADING_COMPONENT_INTERFACE_BUSINESS_LOGIC_SPECIFICATION_20261218.md) |
| **M2.6** | Order execution & exchange confirmation | [PHASE_M2_6_ORDER_EXECUTION_EXCHANGE_CONFIRMATION_INTERFACE_SPECIFICATION_20261218.md](PHASE_M2_6_ORDER_EXECUTION_EXCHANGE_CONFIRMATION_INTERFACE_SPECIFICATION_20261218.md) |
| **M2.7** | Persistence & session management | [PHASE_M2_7_PERSISTENCE_SESSION_MANAGEMENT_INTERFACE_SPECIFICATION_20261218.md](PHASE_M2_7_PERSISTENCE_SESSION_MANAGEMENT_INTERFACE_SPECIFICATION_20261218.md) |
| **M2.8** | Chart & Trading Box | [PHASE_M2_8_CHART_TRADING_BOX_INTERFACE_SPECIFICATION_20261218.md](PHASE_M2_8_CHART_TRADING_BOX_INTERFACE_SPECIFICATION_20261218.md) |
| **M2.9** | Logging, tracing & observability | [PHASE_M2_9_LOGGING_TRACING_OBSERVABILITY_INTERFACE_SPECIFICATION_20261218.md](PHASE_M2_9_LOGGING_TRACING_OBSERVABILITY_INTERFACE_SPECIFICATION_20261218.md) |

---

## Component responsibilities (M2 summary)

| Domain | Productive owner (hybrid) | M2 spec |
|--------|---------------------------|---------|
| Exchange REST / WS ingestion | Legacy worker WS + modular `src/hlm/exchange`; public reference via REST on hot path | M2.1 |
| Exchange data authority / bundles | `compose_exchange_snapshot`, legacy bundle readers, PA store | M2.2 |
| State S0–S10 + lifecycle | `snapshot_derive` + `lifecycle_merge` + dashboard bridge | M2.3 |
| Trade decisions & write gates | `evaluate_trade_coordinator` (TM-C), not harness-only typed evaluator | M2.4 |
| Eight trading components (entry, hedge, TP, re-hedge, close rest, initial TP, BE, completion) | Dashboard `hlm_hedge_execution_v1` / P1HFG tick + strategy calculators | M2.5 |
| Order execution & confirmation | `HlmLiveRealExecutor`, `CentralOrderOperations`, confirm modules | M2.6 |
| Session / preview / drawings persistence | `hlm_live_*_store` + `src/hlm/persistence` | M2.7 |
| Chart, preview sync, Trading Box | `research_charts.js`, `hlm_hedge_manager_v1.js`, live preview modules | M2.8 |
| Execution trace JSONL + V2 component logs | `hlm_execution_trace_v1`, `hlm.observability` | M2.9 |

---

## Confirmed discrepancies (cross-M2, analysis only)

1. **Coordinator vs State Machine position qty** — `coordinator_exposure_qtys` uses `current_*` when freshness allows; SM / P1HFG assess paths prefer `position_authority.observed_rest_*` (M2.3, M2.4, M2.5).
2. **Partial TP quantity basis** — P1HFG `first_hedge_partial_tp_qty` vs preview/chart F2 `partial_close_25_qty` (same numeric illustration, different inputs) (M2.5, M2.8).
3. **Dual hedge-line amend paths** — preview-action-line cancel/replace vs REAL overlay native amend when `hedge_open_real` bound (M2.8).
4. **Hot orchestration path** — `process_p1hfg_tick` + per-action gates; not `IntegratedTradingExecutionPipeline` / typed-only TM evaluator (M2.4, M2.5).
5. **Overlay delivery lag** — session patch vs `overlay_delivery` timing (C01–C03 trace evidence) (M2.8, M2.9).
6. **Post-fill REST vs ledger** — `post_fill_rest_ledger_mismatch` after operator flat (tg11 trace; out of scope for external close RCA) (M2.2, M2.9).

---

## Structural risks (not measured as regressions)

- Hybrid **legacy dashboard + modular `src/hlm`** duplicate bodies and bridges until approved cutover phases (M0–M1C, M2.6–M2.7).
- **V2 chart integration flag** bifurcates preview line mutation (`HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION`) (M2.8).
- **Dual logging planes** — JSONL execution trace vs component `log_decision` without unified correlation schema (M2.9).
- **Sequential REST compose** on preview FULL finalize (performance concern, not functional proof) (M2.2, M2.9).
- **M1B redundant dual-write** on central snapshot (documented in M1B; persistence paths in M2.7).

---

## Insufficient evidence (preserved for M3)

| Topic | Notes | Evidence |
|-------|--------|----------|
| **~2926 ms Hedge Open interval** | Inside `submit_line_order` before `order_plan`; **no** matching trace lines in tg11 slice | [LATENCY_CORRELATION_20261218.md](../../hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_AGENT2_ARCHITECTURE_AUDIT_20261218/LATENCY_CORRELATION_20261218.md), [HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_REAL_TRACE_ANALYSIS_20261218.md](../../research/hlm_real/HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_REAL_TRACE_ANALYSIS_20261218.md) |
| `hedge_line_timing` / internal submit marks | Code exists (`HedgeExecutionTiming`); **not** in preserved tg11 JSONL or session archive | M2.6, M2.9 |
| Preview prepare / light `real/state` tail latencies | p50 known; multi-second tails **not** reconstructed from slice | M2.9 |
| Close Rest full lifecycle on tg11 | Not observed in coordinator gates for that trade window | M2.5, M2.9 |
| Logging-related execution latency | **Not assumed** without measurement | M2.9 |

**Measured intervals (preserve, do not re-attribute):** Primary entry gate → REST **~826 ms**; Hedge Open gate → create **~3709 ms** (includes **~2926 ms** untraced); Re-Hedge gate → create **~1490 ms**.

---

## Existing safety mechanisms that must be preserved

Per M0–M1C and M2 specs (non-exhaustive; implementation must not weaken):

- REAL arming gates (`real_execution_armed`, live preview locks, dev sandbox blocks).
- `serialized_setup` / `personal_amend_lock` / session revision checks on REAL mutations.
- Coordinator **write authorization** and pending-intent serialization.
- Order ownership / `order_link_id` / `live_line_ref` binding.
- Position authority confirmed store and post-fill reconcile paths.
- `trade_generation` worker sync and stale-revision rejection.
- Execution trace redaction and fail-soft observability emit.
- Pool runtime freeze and production restart policy (`systemctl --user restart dashboard.service`).
- Frozen personally verified REAL baseline tag `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261218` @ `0bc51292` (legacy V1 line; unchanged by M2).

---

## Unresolved architecture decisions (operator approval before M3)

Consolidated from M2.1–M2.9 final sections (implementation not authorized here):

1. Single position-qty authority contract across coordinator, SM, and chart display.
2. Partial TP quantity display vs worker authority alignment.
3. Hedge-open operator amend: preview CR vs REAL overlay native-only when bound.
4. Mandatory persistence of `hedge_line_timing` into JSONL on every REAL submit.
5. Production default for `HLM_EXECUTION_TRACE_MODE` (STANDARD vs FULL) and observability volume.
6. V2 `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION` rollout criteria.
7. RCA hierarchy: JSONL execution trace vs component diagnostic logs.
8. Adjunct audits (`hlm_live_real_audit_v1`, entry drag audit) vs trace-only compliance.

---

## Existing test coverage (documentation references)

- **Execution trace:** `dashboard/research_charts/tests/test_hlm_execution_trace_v1.py`, `test_hlm_execution_trace_e2e_v1.py`, P6-WS6a/b suite (see M2.9).
- **Architecture / package:** `tests/hlm_v2/test_architecture_import_graph.py`, `test_package_structure.py`, `test_observability.py` (DEV worktree).
- **Chart / preview / drag:** numerous `test_hlm_p5b_*`, `test_hlm_separation_*`, `test_hlm_realtime_drag_*` (M2.8).
- **Persistence:** `tests/hlm_v2/test_real_session_store.py` (DEV).

Tests cite behavior; **M2 documentation does not claim** full green production regression or REAL verification.

---

## Preserved runtime evidence paths (may be untracked in worktree)

| Artifact | Path |
|----------|------|
| Agent2 latency correlation | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_AGENT2_ARCHITECTURE_AUDIT_20261218/LATENCY_CORRELATION_20261218.md` |
| C01–C03 post-deploy trace analysis | `research/hlm_real/HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_REAL_TRACE_ANALYSIS_20261218.md` |
| Condensed timeline slice | `research/hlm_real/HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_TRACE_SLICE_20261218/` |

References preserved in M2.6/M2.8/M2.9; files may exist locally without being part of this commit unless separately staged.

---

## M3 prerequisites and scope boundary

**Prerequisites (from M2 STOP gates):**

- Operator joint review of all nine M2 specifications and this index.
- Explicit resolution or acceptance of unresolved decisions listed above.
- No M3 implementation without separate CONTROLLED plan and operator approval per `Master_Prompt.md`.

**M3 scope boundary (not started by this checkpoint):**

- Architecture corrections, cutover phases, or modular retirement **only** under approved plans.
- No implication that M2 analysis authorizes code change, production deploy, or exchange operations.

---

**STOP** — await operator review before **M3.1**.