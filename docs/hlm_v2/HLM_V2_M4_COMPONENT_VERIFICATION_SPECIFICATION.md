# HLM V2 — component verification specification (M4)

**Preservation date:** 2026-12-18  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**  
**Source artifact:** `HLM_V2_M4_ORIGINAL_REPORT.txt` (operator-recovered ChatGPT planning session)  
**Artifact integrity (SHA256, no trailing newline):** `0de1655126b58f670cecba21977707b698b48da074fd2889db3e528cbf48c8da`  
**Related:** [M3 architecture](HLM_V2_M3_APPROVED_TARGET_ARCHITECTURE.md) · [M3.1 business logic](PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md) · [M5 roadmap](HLM_V2_M5_COMPONENT_DEVELOPMENT_ROADMAP.md)

---

## Current canonical authority (supersedes historical references below)

| Field | Value |
|-------|--------|
| **Active branch** | `hlm-v2` |
| **Active source root** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Immutable functional recovery bytes** | `b624027770272e868d131dd722fd29a9e4d2ddb8` · tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |
| **1038-path functional manifest** | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_SINGLE_SOURCE_BASELINE_20261218/manifests/source_post.sha256` |
| **Architecture documentation checkpoint (historical evidence)** | `6fc93e479e94edb46ffb4aecffb2c77ea9ca36ef` |

References in the preserved body to `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`, branch `feature/hlm-modular-v2-v1`, DEV HEAD alignment, or synchronization between trees are **historical planning evidence only**. The **sole active HLM development authority** is `hlm-v2` at the canonical repository root above. No historical source transfer or worktree synchronization is authorized by this document.

### Functional development baseline (operator resolution 2026-12-18)

The historical **`BASELINE_DECISION_REQUIRED`** blocker named in the preserved M5 roadmap body is **RESOLVED** and **SUPERSEDED** by the approved single-source authority decision. The **sole functional development baseline** is the normalized **1038-path** source inventory on branch **`hlm-v2`** at the canonical repository root (manifest under `HLM_V2_SINGLE_SOURCE_BASELINE_20261218`). No DEV/backend alignment workshop, historical source synchronization, chart-byte transfer, or additional baseline workshop is required.

Tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` @ `b6240277` remains an **immutable functional recovery reference** for comparison; it does not reinstate a second active development tree.

**Next component work (after M6):** Phase 1 — Public WebSocket, Private WebSocket, and REST — verification-only initially. Unresolved business decisions (U-01–U-12, BL-19, BL-22, and related items) remain as assigned to their future phases in the preserved specification below.

### Simplified development workflow (operator-approved 2026-12-18, M6)

1. **Assignment scope** — `HLM_ASSIGNMENT_SCOPE_FILE` mandatory for HLM commits (see `hlm_assignment_scope_staged_v1.py`).  
2. **Regression (Gate E option B)** — assignment-specific commands only; document waived unavailable historical gates; no false full-regression PASS.  
3. **Logs** — component log verification mandatory per package.  
4. **Diff** — independent review of final source vs approved plan.  
5. **REAL** — operator-controlled REAL acceptance decisive; automated tests insufficient alone.  
6. **Production** — separate operator approval; safe maintenance window for functional edits (see `AGENTS.md`).  
7. **Checkpoint** — commit, unique recovery tag, push, remote verify.

### Binding clarifications (preservation assignment)

1. M4 Gates A–I remain mandatory per assignment scope; **Gate E** uses explicit commands (option B) when historical gate scripts or trees are unavailable — document deviations; preserved body references to `hlm_v2_mandatory_legacy_regression_gates_v1.sh` are **historical** where that script is absent on `hlm-v2`.  
2. Component logging verification is required for **every** component development package, not only assignments that modify logging.  
3. Environment flags alone are **insufficient** to demonstrate technical exchange and production isolation (M6 enforces).  
4. Documented test coverage does **not** imply tests passed on the current baseline unless separately evidenced.  
5. Existing functional components must be verified and preserved; only **demonstrated** defects justify functional corrections.  
6. **M6** technical protection verification remains mandatory before functional implementation.  
7. Production activation and personal REAL acceptance (M4 Gate J) require **separate** operator approval.  
8. Authenticated exchange verification and historical REAL session inconsistencies remain **deferred and unresolved**.

---

## Preserved specification (verbatim)

The following section is the complete approved M4 report. Do not treat summaries elsewhere as normative if they differ.

---

## A. Protocol confirmation

| Item | Value |
|------|--------|
| **Global Master Development Protocol** | **V1.0.2** |
| **HLM Master Operating Protocol** | **V5** |
| **Mode** | **CONTROLLED**, **READ_ONLY_ANALYSIS** — no implementation or test execution |
| **Architecture checkpoint** | `6fc93e479e94edb46ffb4aecffb2c77ea9ca36ef` |
| **Production recovery bytes** | `b624027770272e868d131dd722fd29a9e4d2ddb8` |

**Scope note:** Tests exist in **two trees**: canonical DEV (`/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`) and **frozen productive** (`dashboard/research_charts/tests/` @ `b6240277`). DEV presence ≠ production-byte coverage unless the same test file exists on the productive baseline and targets productive modules.

---

## B. Existing component test inventory (summary)

Legend: **P** = productive path (dashboard/worker modules); **H** = harness/modular-only; **Ind**** = independently runnable with stated env; **Ev** = recorded evidence (checkpoint/docs), not re-run here.

| Component | Primary test paths (DEV / prod) | Representative functions | Class | Path | Coverage | Gaps |
|-----------|--------------------------------|--------------------------|-------|------|----------|------|
| **Public WS** | `tests/hlm_v2/test_exchange_bybit_websocket_public_market_price.py` | lifecycle, price decode | Unit/integration | Modular `src/hlm/exchange` | **P** (modular); chart hot path often REST | Full chart+public WS E2E on productive |
| **Private WS** | DEV: `test_exchange_bybit_websocket_private_{lifecycle,event_normalize,reconnect_recovery,continuous_runtime}.py`; prod: `test_hlm_tg20_ws_private_ingestion_wake_v1.py`, `test_hlm_unified_direction_ws_adapter_v1.py` | parse, reconnect, ingest | Integration | **P** worker path in prod tests | Dedupe/ownership chains partially in `test_hlm_p6_ws*.py` (prod) |
| **REST adapter** | DEV: `test_exchange_bybit_rest_*.py` (open_orders, wallet, history, observability, cutover); prod: OM/trace tests via `test_hlm_execution_trace_root_cause_v1.py` | normalization, routing | Unit/integration | **P** when via dashboard OM; **H** when port-only | Full productive OM wrapper parity per endpoint |
| **Exchange Data Authority** | DEV: `test_exchange_bybit_rest_snapshot_compose.py`; prod: `test_hlm_p1hc_entry_only_preparation_v1.py` (bundle stub), `test_hlm_separation_p0_real_prepare_independent_v1.py` | compose sections, prepare bundle | Integration | **P** prepare/finalize | Sequential compose timing not a functional gate |
| **Accounting** | DEV: `test_central_accounting_foundation.py`, `test_accounting_persistence_recovery.py`, `test_accounting_gate_convergence.py`; prod: `test_hlm_tg21_lifecycle_accounting_gate_v1.py`, `test_hlm_new_entry_start_accounting_reconcile_v1.py` | ledger, gates | Unit/integration | Mixed **P**/modular | Full-cycle economics vs BL-14 fees/funding in one replay |
| **State Machine** | DEV: `test_central_state_machine_foundation.py`, `test_state_machine_equivalence.py`, `test_central_state_machine_integration.py`; prod: derives via lifecycle tests in E2E/dry-run | S0–S10 derive, S10 gate | Unit/integration | **P** in dry-run (`test_real_dry_run_full_lifecycle.py` DEV) | BL-19 final-exit phase mapping **DECISION_REQUIRED** |
| **Trading Manager** | DEV: `test_central_trading_manager_*.py`; prod: `test_hlm_trade_coordinator_p5_enforcement_v1.py`, `test_hlm_trade_coordinator_p4_shadow_v1.py` | write gates, enforcement | Integration | **P** coordinator; **H** central TM evaluator | Harness `IntegratedTradingExecutionPipeline` tests **not** productive authority |
| **Primary Entry** | prod: `test_hlm_p1hc_entry_only_preparation_v1.py`, `test_hlm_prepare_entry_qty_sync_v1.py`; DEV: `test_execute_start_clean_start_orchestration_v1.py`, `test_entry_calculator.py` | start, clean-start, qty | Integration/unit | **P** | T03 partial-fill limit entry **PARTIALLY_COVERED** (BL-22 deferred) |
| **Initial TP** | prod: `test_hlm_tg20_initial_long_tp_operator_amend_v1.py`, `test_hlm_real_order_identity_and_initial_tp_fix_v1.py` | TP sync, amend | Mock/integration | **P** | SHORT-primary initial TP REAL **MISSING** personal verify |
| **Hedge Open** | prod: `test_hlm_verified_hedge_create_path_restored_v1.py`, `test_hlm_live_p3_v1.py`; DEV: `test_hedge_calculator.py` | create path, qty 50% | Regression/unit | **P** | Internal submit timing (`hedge_line_timing`) **MISSING** assertion |
| **Partial TP** | prod: `test_hlm_partial_tp_reuse_v1.py`, `test_hlm_partial_tp_native_amend_v1.py`, `test_hlm_live_p3_v1.py`; DEV: `test_partial_tp_calculator.py` | reuse, overlay C01, amend | Regression/mock | **P** | **50% executed hedge** vs F2 preview basis **DECISION_REQUIRED** for normative asserts |
| **Re-Hedge** | prod: `test_hlm_dynamic_rehedge_v1.py`; DEV: `test_rehedge_calculator.py`, `test_close_rest_rehedge_coordination_v1.py` | dynamic rehedge, coord | Unit/integration | **P** | T12 partial fills during RH **MISSING** explicit |
| **Close Rest** | prod: `test_hlm_automatic_close_rest_v1.py`, `test_hlm_close_rest_offset_v1.py`, `test_hlm_tg20_close_rest_deferred_activation_v1.py`; DEV: `test_close_rest_calculator.py`, `test_close_rest_cancel_pending_intent_finalize_v1.py` | offset, defer, cancel | Regression/unit | **P** | tg11 Close Rest lifecycle **NOT_EXERCISED** in personal REAL |
| **Dynamic BE** | prod: `test_hlm_p5a_combined_be_v1.py`, `test_hlm_tg8_real_be_execution_path_v1.py`; DEV: `test_break_even_calculator.py` | combined BE, exit sync | Regression/unit | **P** | BL-15 manual price vs worker resync **PARTIALLY_COVERED** |
| **Trade Exit / S10** | DEV: `test_real_dry_run_full_lifecycle.py` (`evaluate_s10_completed_eligibility`); prod: `test_hlm_unified_long_release_candidate_s9_v1.py`, completion ticks in E2E | S10, flat, cleanup | Integration | **P** dry-run | BL-18/DL-007 exit sequencing **DECISION_REQUIRED** |
| **Order Preparation** | prod: P1HC, P3, prepare modules in matrix tests (`test_hlm_auto_v2_matrix_v1.py`) | rebuild, precision | Regression | **P** | Per-action payload golden set not unified |
| **Order Execution** | DEV: `test_execution_canonical_ops_integration.py`, `test_execution_central_foundation.py`; prod: confirm paths in E2E, `test_hlm_persistent_sync_busy_lifecycle_v1.py` | submit, confirm, busy | Integration | **P** `HlmLiveRealExecutor` | Unknown-outcome exhaustive matrix **PARTIALLY_COVERED** |
| **Persistence** | DEV: `test_real_session_store.py`, revision tests; prod: clean-start/worker gen tests | atomic write, revision | Unit/integration | **P** + modular store | Post-ACK persist failure scenarios **PARTIALLY_COVERED** |
| **Preview** | DEV: `test_preview_drag_disarmed_idempotent_v1.py`, `test_p1_assign_drag_perf_regression_v1.py`; prod: separation/prepare tests | drag, revision, prepare | Integration | **P** | Full T01 validation matrix **PARTIALLY_COVERED** |
| **Chart** | DEV: `test_chart_*`, `test_dashboard_chart_api_integration.py`, `test_central_chart_line_*`; prod: `test_hlm_canonical_chart_lines_v1.py`, separation P6* browser | lines, overlays, sync | Integration/browser | **P** JS via node (`hlm_live_preview_drag_dispatch_v1.test.js`) + browser | C01 overlay: **mock** in `test_hlm_partial_tp_native_amend_v1.py`; REAL overlay delivery integration test **MISSING** |
| **Trading Box** | DEV: `test_trading_box_and_drag_sync_browser_v2.py`; prod: `test_hlm_trading_panel_ui_redesign_v1.py`, `test_hlm_trading_box_2x2_*.py` | compose, bindings | Browser/mock | **P** UI contracts | Full REAL poll fingerprint (C03) **PARTIALLY_COVERED** (fingerprint contract tests, not browser REAL) |
| **Component logging** | DEV: `test_observability.py`, `test_observability_rotation_retention.py`, `test_dashboard_observability_*.py`, exchange REST observability tests | routing, redaction, rotation | Unit | Modular + bootstrap | Cross-plane JSONL ↔ component log correlation **MISSING** |
| **Central execution trace** | prod: `test_hlm_execution_trace_v1.py`, `test_hlm_execution_trace_e2e_v1.py`, `test_hlm_execution_trace_root_cause_v1.py`, `test_hlm_p6_ws6*.py`, `test_hlm_pre_live_trace_completion_v1.py` | emit, ingest, queue overflow | Unit/integration | **P** sole writer | `hedge_line_timing` in JSONL **MISSING** (future req A10) |

---

## C. Normal trading test matrix T01–T18

Normative: `PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md`. **Complete fills** assumed unless noted.

| ID | Scenario | Classification | Existing anchors (not executed here) |
|----|----------|----------------|--------------------------------------|
| **T01** | Preview prepare/validate | **PARTIALLY_COVERED** | `test_hlm_p1hc_*`, `test_hlm_separation_p0_*`, `test_preview_drag_disarmed_*`, `test_p1_assign_drag_perf_*` |
| **T02** | Primary market entry + confirmed fill | **COVERED_EXISTING** | `test_hlm_final_e2e_functional_acceptance_v1.py`, `test_real_dry_run_full_lifecycle.py`, tg11 trace (Ev, partial) |
| **T03** | Limit entry partial + final fill | **DECISION_REQUIRED** | BL-22 deferred; some OM confirm tests **PARTIALLY_COVERED** |
| **T04** | Initial TP create/confirm | **COVERED_EXISTING** | `test_hlm_tg20_initial_long_tp_operator_amend_v1.py` |
| **T05** | Initial Hedge Open calc + execution | **COVERED_EXISTING** | `test_hlm_verified_hedge_create_path_restored_v1.py`, `test_hlm_live_p3_v1.py`, `test_hedge_calculator.py` |
| **T06** | Partial initial hedge fill + remaining target | **PARTIALLY_COVERED** | P1HFG/worker tests implicit; explicit qty assert **MISSING** vs BL-05 |
| **T07** | Full initial hedge + Partial TP prep | **PARTIALLY_COVERED** | `test_hlm_partial_tp_reuse_v1.py` (productive rule strings); basis **DECISION_REQUIRED** |
| **T08** | Partial TP partial fill | **PARTIALLY_COVERED** | P1HFG lifecycle tests; normative partial-fill **DECISION_REQUIRED** (BL-22) |
| **T09** | Partial TP complete + hedge-cycle coord | **COVERED_EXISTING** | `test_tg5_partial_tp_close_rest_coordination_v1.py`, coordinator enforcement |
| **T10** | Close Rest first → Re-Hedge qty restore | **COVERED_EXISTING** | `test_close_rest_rehedge_coordination_v1.py::test_close_rest_fill_triggers_rehedge_qty_amend_path` — **verify** against BL-09 after U-01 resolved |
| **T11** | Re-Hedge first → Close Rest cancel confirmed | **COVERED_EXISTING** | `test_close_rest_rehedge_coordination_v1.py::test_confirmed_rehedge_fill_cancels_close_rest` |
| **T12** | Partial fills during RH/CR | **MISSING** | BL-22 |
| **T13** | Repeated hedge cycles | **PARTIALLY_COVERED** | `test_hlm_auto_v2_matrix_v1.py`, isolated tick tests in KNOWN_LEGACY doc |
| **T14** | Dynamic BE (PnL, fees, funding) | **PARTIALLY_COVERED** | `test_hlm_p5a_combined_be_v1.py`, `test_break_even_calculator.py`; funding-only BE **DECISION_REQUIRED** (BL-22) |
| **T15** | Initial TP → Dynamic BE transition | **PARTIALLY_COVERED** | `test_hlm_tg8_real_be_execution_path_v1.py`, dry-run lifecycle |
| **T16** | Normal exit + terminal order cleanup | **PARTIALLY_COVERED** | Dry-run S10; **BL-16** chart removal **PARTIALLY_COVERED** (overlay tests, not full REAL) |
| **T17** | Strict S10 completion | **COVERED_EXISTING** | `test_real_dry_run_full_lifecycle.py`, `test_hlm_unified_long_release_candidate_s9_v1.py` |
| **T18** | SHORT-primary mirror | **PARTIALLY_COVERED** | `test_short_primary_*` (prod mock), `test_real_dry_run_full_lifecycle.py` SHORT dry-run; personal REAL **MISSING** (U-11) |

---

## D. Safety and exchange evidence matrix

| Topic | Classification | Existing tests / evidence |
|-------|----------------|----------------------------|
| REST ACK ≠ confirmed state | **COVERED_EXISTING** | Confirm modules in E2E/dry-run; `test_hlm_p1hc_entry_only_preparation_v1.py` private-read blocks |
| Untriggered conditional vs fill | **COVERED_EXISTING** | Hedge create confirm (`confirm_hedge_stop_market_create` paths in M2.6 tests) |
| Filled / Cancelled / Rejected | **PARTIALLY_COVERED** | `test_hlm_persistent_sync_busy_lifecycle_v1.py`, cancel auth testkit |
| Unknown exchange outcomes | **PARTIALLY_COVERED** | Reconcile tests; not exhaustive matrix |
| Missing from open-order snapshot | **PARTIALLY_COVERED** | `test_hlm_partial_tp_native_amend_v1.py` delayed bind |
| Duplicate WS executions | **COVERED_EXISTING** | `test_hlm_p6_ws6a_*`, dedupe in worker tests |
| Partial execution events | **PARTIALLY_COVERED** | WS parse tests; BL-22 deferral |
| WS disconnect/reconnect | **COVERED_EXISTING** | `test_exchange_bybit_websocket_private_reconnect_recovery.py`, prod WS lifecycle |
| REST reconcile after reconnect | **PARTIALLY_COVERED** | `test_reconciliation_ws_rest_confirmation.py`, post-fill retry timing (DEV) |
| Stale/conflicting position evidence | **COVERED_EXISTING** | `test_dependent_position_writes_blocked_observability.py`, PA persist failure chain |
| REST read failure | **COVERED_EXISTING** | `test_hlm_execution_trace_root_cause_v1.py` `_RestFailOM`, P1HC blocks |
| Pending-intent protection | **COVERED_EXISTING** | `test_close_rest_cancel_pending_intent_finalize_v1.py`, coordinator denials |
| Ownership / generation | **COVERED_EXISTING** | `test_hlm_worker_trade_generation_reset_v1.py`, `test_trade_generation_production_integrated_lifecycle.py`, `test_clean_start_concurrent_disk_bindings_v1.py` |
| Coordinator authorization | **COVERED_EXISTING** | `test_hlm_trade_coordinator_p5_enforcement_v1.py` (mandatory gate) |
| Session revision conflicts | **COVERED_EXISTING** | `test_real_start_session_revision_conflict.py` |
| Persist failure after exchange ACK | **PARTIALLY_COVERED** | `test_worker_pa_persist_fail_closed_chain.py`, `REASON_PERSIST_FAILED` obs tests |
| Restart/recovery | **PARTIALLY_COVERED** | `test_real_failure_recovery_resilience.py`, clean-start lifecycle |
| Safe RESET | **COVERED_EXISTING** | `test_safe_reset_setup_v2.py`, `test_hlm_p11f_sim_reset_regression_v1.py` (prod) |

Manual external closure: **NOT_APPLICABLE** to normal matrix; stale session documented in C01–C03 checkpoint only.

---

## E. Protected Chart and Trading Box regression matrix

| Capability | Classification | Evidence / tests |
|------------|----------------|------------------|
| Define & Assign | **COVERED_EXISTING** | `test_hlm_canonical_chart_lines_v1.py`, chart line integration (DEV) |
| Preview drag | **COVERED_EXISTING** | `test_p1_assign_drag_perf_regression_v1.py`, `hlm_live_preview_drag_dispatch_v1.test.js` |
| Rapid consecutive drag | **PARTIALLY_COVERED** | Revision/queue tests; full rapid REAL sequence **MISSING** |
| Reload / line reconstruction | **PARTIALLY_COVERED** | `test_chart_baseline_restore_contract_v1.py`, separation tests |
| RESET | **COVERED_EXISTING** | `test_safe_reset_setup_v2.py`, browser RESET screenshots (reports/, Ev) |
| REAL Hedge Open line | **Personally REAL partial** (Ev) + **mock** amend/drag tests |
| REAL Partial TP (C01) | **Mock COVERED** (`append_real_partial_tp_overlay_*`); **REAL delivery** partial (tg11 Ev, not full gate) |
| REAL Re-Hedge line | **Personally REAL partial** (Ev) + `test_hlm_dynamic_rehedge_v1.py` |
| REAL Close Rest | **Mock COVERED**; **REAL personal NOT_EXERCISED** (tg11) |
| Native amend | **COVERED_EXISTING** | `test_hlm_partial_tp_native_amend_v1.py`, `test_hlm_native_amend_latency_*` |
| Confirmed amend persistence | **PARTIALLY_COVERED** | Native amend tests; cross-reload REAL **MISSING** |
| **C02 uncertain amend UI** | **NOT_EXERCISED** | Checkpoint scope; **no** `needs_reconcile`/`uncertain` test in prod suite |
| Line/overlay identities | **COVERED_EXISTING** | Separation P3/P6, canonical overlay tests |
| Overlay refresh (C03) | **PARTIALLY_COVERED** | Contract/fingerprint tests; not browser REAL |
| Trading Box qty/state/PnL | **Browser PARTIALLY_COVERED** | `test_hlm_trading_box_2x2_ui_browser_v1.py`, `test_trading_box_and_drag_sync_browser_v2.py` |

Do **not** treat TG11 as complete REAL verification (per checkpoint).

---

## F. Offline replay capabilities and essential gaps

**Sufficient today (productive path, no live exchange):**

- `build_final_e2e_env` + `_FinalE2EFakeOM` (`test_hlm_final_e2e_functional_acceptance_v1.py`)
- `test_real_dry_run_full_lifecycle.py` — worker tick, WS inject, mocked OM, isolated `tmp_path` session/preview, **S0–S10** LONG + SHORT
- `test_long_primary_complete_trading_chain_integration_v1.py` — extended chain + ledger replay
- Env: `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`, unset `HLM_LIVE_REAL_EXEC_DATA_DIR` (mandatory gates script)

**Capabilities present:** controlled REST/OM responses, WS inject, partial scenario hooks (limited), deterministic sequences in dry-run, productive coordinator + P1HFG via dashboard imports, session persistence isolation, state derivation via productive modules.

**Gaps (smallest missing capability, not a new framework):**

1. **Single fixture** driving T10/T11 with **normative BL-09/BL-10 quantities** after **DECISION_REQUIRED** items closed (today: coordination tests exist but BL partial-TP basis unresolved).
2. **Trace assertion helper** for mandatory `hedge_line_timing` / key coordinator stages in dry-run (read JSONL in test — **MISSING** spec only).
3. **C02 uncertain-amend** browser or HTTP integration test (currently **MISSING**).
4. Do **not** adopt `IntegratedTradingExecutionPipeline` as replay authority (**H** only).

---

## G. Component logging verification matrix

| Requirement | Classification | Existing |
|-------------|----------------|----------|
| Component log routing | **COVERED_EXISTING** | `test_observability.py`, `test_dashboard_observability_startup_v1.py`, REST observability tests |
| Input/calc/decision evidence | **PARTIALLY_COVERED** | `log_decision` tests; per-component completeness varies (M2.9) |
| ACK/confirm evidence | **PARTIALLY_COVERED** | Trace E2E tests (prod); modular partial |
| Resulting state / persist | **PARTIALLY_COVERED** | `trace_session_persist` tests |
| Correlation ids | **PARTIALLY_COVERED** | Trace ingest tests; cross-plane **MISSING** |
| Duration/errors | **PARTIALLY_COVERED** | HTTP timing tests; `hedge_line_timing` persist **MISSING** |
| Redaction | **COVERED_EXISTING** | `test_exchange_bybit_rest_observability.py`, WS lifecycle no-secrets |
| Logging failure isolation | **COVERED_EXISTING** | `test_hlm_p6_ws6a_queue_overflow_safety_v1.py`, bootstrap fail-soft |
| Rotation/retention | **COVERED_EXISTING** | `test_observability_rotation_retention.py` |
| **One central trace writer** | **COVERED_EXISTING** | `test_hlm_execution_trace_v1.py`, policy in `src/hlm/observability/execution_trace.py` |
| **HedgeExecutionTiming persistence** | **MISSING** | Future verification requirement (A10/BL-23); document only |

---

## H. Mandatory regression gates and known commands

**Per-assignment (minimum):**

| Gate | Requirement |
|------|-------------|
| **A** | Component unit tests for touched `src/hlm` + legacy calculators if affected |
| **B** | Component integration with mocked exchange |
| **C** | Interface tests (API/coordinator/preview) for changed contracts |
| **D** | Applicable T01–T18 replay (dry-run/E2E env) |
| **E** | Mandatory legacy + V2 architecture gates below |
| **F** | Chart/TB tests if `research_charts.js`, `hlm_hedge_manager_v1.js`, preview drag, overlays, RESET touched |
| **G** | Observability routing/redaction if logging touched |
| **H** | Scope diff vs approved plan; hygiene pre-commit |
| **I** | Commit, recovery tag, push, `git ls-remote` verify |
| **J** | Production deploy + personal REAL — **separate** operator approval |

**Milestone-level (M3+ implementation waves):**

```bash
# From repo root — documented in KNOWN_LEGACY_REGRESSION_BASELINE.md
./hedge_line_manager_v1/tools/hlm_v2_mandatory_legacy_regression_gates_v1.sh
```

```bash
# V2 architecture + package (typical DEV checkpoint)
cd /home/telgenbuescher/git_worktrees/hlm-modular-v2-dev
PYTHONPATH="src:$PWD" python3 -m pytest tests/hlm_v2/test_architecture_import_graph.py \
  tests/hlm_v2/test_package_structure.py tests/hlm_v2/test_architecture_contracts.py -q
```

```bash
# Broader V2 suite (assignment-scoped subsets preferred over full 145 files)
PYTHONPATH="src:$PWD/dashboard:$PWD" python3 -m pytest tests/hlm_v2/ -q --tb=line
# Production-tree legacy (when validating against dashboard/tests layout):
cd dashboard && PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python3 -m pytest \
  research_charts/tests/test_hlm_execution_trace_v1.py -q
```

```bash
python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"
```

**Mandatory env (from gates script):** `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`, `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`, `POOLS_OB_DELTA_BOT_ROOT` set per `KNOWN_LEGACY_REGRESSION_BASELINE.md`.

---

## I. Test environment isolation requirements

| Requirement | Evidence |
|-------------|----------|
| No real exchange writes | `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` in mandatory gates; dry-run OM |
| No production runtime mutation | `hlm_test_isolation_v1`, tmp_path session roots, unset production data dirs |
| No production session/log modification | Tests must not target `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` user_data |
| Isolated persistence | `tmp_path` / pytest fixtures in dry-run and E2E |
| Mocked transport | `_FinalE2EFakeOM`, exchange mock flags |
| No production service interaction | Browser tests use dev ports/mocks unless explicitly operator-authorized |
| Technical Cursor/production write enforcement | **A14 / M6** — separate; not verified here |

---

## J. Essential missing tests (prioritized)

| P | Component / scenario | Gap |
|---|----------------------|-----|
| 1 | **C02 uncertain amend** | No automated test for `needs_reconcile` + UI `keep_pending` |
| 2 | **BL-18 / DL-007 / DL-006** | No normative test expectations until **DECISION_REQUIRED** closed |
| 3 | **Partial TP basis (BL-06)** | Assert 50%×**executed hedge** vs preview F2 after decision |
| 4 | **HedgeExecutionTiming → JSONL** | BL-23 future gate |
| 5 | **T03/T08/T12 partial-fill normal flow** | BL-22 deferred scenarios |
| 6 | **Close Rest REAL personal path** | Not in tg11; mock only |
| 7 | **C01 overlay end-to-end** | Server `composed_overlays` + client `syncOverlays` integration |
| 8 | **Cross-plane log correlation** | JSONL `action_id` ↔ component log |
| 9 | **SHORT-primary personal REAL** | Dry-run only today |
| 10 | **BL-19 final exit phase** | No SM field — tests **DECISION_REQUIRED** |

---

## K. Business decisions required before finalizing test expectations

- **U-01** BL-18 vs DL-007 (remainder auto-close vs independent exits)  
- **U-02** DL-006 profitable full-close vs BL-18  
- **U-03** Partial TP quantity authority (P1HFG vs preview)  
- **BL-19** final exit phase representation  
- **BL-22** partial fills / unknown outcomes / interleaving  
- **T03/T08/T12** expected pass criteria until BL-22 resolved  

---

## L. Recommended minimum verification package per component

| Component | Minimum package |
|-----------|-----------------|
| Transport (REST/WS) | Modular exchange tests + one prod worker WS test if touching ingest |
| EDA / PA | `snapshot_compose` or prepare bundle test + PA foundation/legacy parity |
| SM / TM | `state_machine_equivalence` + `test_hlm_trade_coordinator_p5_enforcement_v1.py` |
| Strategy calculators | `test_*_calculator.py` + relevant legacy MODS gate file |
| Execution | E2E or dry-run slice + confirm module unit test |
| Persistence | `test_real_session_store.py` + revision conflict test |
| Preview/Chart/TB | Preview drag regression + canonical chart lines + **Gate F** browser if JS touched |
| Observability | `test_observability.py` + trace emit test if trace touched |
| End-to-end milestone | `hlm_v2_mandatory_legacy_regression_gates_v1.sh` + `test_real_dry_run_full_lifecycle.py` + architecture AST |

---

**STOP** — M4 specification ready for joint review before M5. No tests run, no files created, no Git changes.
