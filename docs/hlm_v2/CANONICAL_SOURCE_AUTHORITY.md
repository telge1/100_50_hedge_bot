# HLM Modular V2 — canonical source authority

**Single entry document** for where HLM V2 is developed, what was consolidated, and how to navigate the project. Do not duplicate this authority elsewhere; other docs link here.

**Organization status:** `HLM_V2_TWO_BRANCH_DEVELOPMENT_ORGANIZATION_VERIFIED` (when policy + preflight checks complete).  
**Functional status:** `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — not functionally verified until mandatory gates pass.

---

## 1. Canonical identity

| Field | Value |
|-------|--------|
| Repository | `telge1/100_50_hedge_bot` (private `origin`) |
| Worktree | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| Branch | `feature/hlm-modular-v2-v1` |
| Workspace | `hlm-modular-v2.code-workspace` |

**Evolving tip:** `git rev-parse HEAD` on the canonical branch — advances with every approved commit.  
**Verify remote:** `git fetch origin && git rev-parse HEAD origin/feature/hlm-modular-v2-v1`.

All new HLM V2 work continues from this lineage sequentially (one assignment at a time). Historical recovery branches and integration-only branches are **preservation references**, not development targets.

---

## 2. Consolidated source checkpoint (fixed reference)

One-time merge of the recovery functional foundation into the feature branch. This SHA is a **checkpoint**, not a substitute for current `HEAD`.

| Field | Value |
|-------|--------|
| Merge commit | `5f932daadff68e86fe0cdda6eb90f54c8cd758f7` |
| Parent (feature pre-merge) | `5586bed1b52f0986c4347b054a2b654cc6731dca` |
| Parent (functional foundation) | `28cb6961522b60791e5cb8a3eb0cc6abf56e6f07` |
| Recovery tag (source QA pending) | `recovery-hlm-v2-consolidated-source-qa-pending-20261217T1615Z` |
| Phase 1 preservation tag | `recovery-pre-hlm-v2-consolidation-phase1-20261217T1810Z` → `5586bed1` |

Functional Git content at consolidation matches foundation **`28cb6961`** for all trading/integration paths, plus twelve historical documentation paths from the feature line and GOLDEN HTML cache-bust alignment (`research_charts.html` SHA256 `72ef70cc…`).

Excluded from canonical tip: `b98c002a` accounting convergence body; prod-only orphan modules (`hlm_live_close_rest_manual_drag_v1`, `hlm_live_close_rest_projection_v1`, `hlm_prepared_local_drawing_mutation_v1`); unverified WIP A+B (preserved externally).

Evidence: merge commit message; `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_REAL_TRADING_BASELINE_PARTIALLY_PERSONALLY_VERIFIED_20261217/`.

---

## 3. Production vs canonical Git

| Role | Path / note |
|------|-------------|
| **Canonical development source** | This worktree + `feature/hlm-modular-v2-v1` |
| **Production research dashboard runtime** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` (port **3000**, systemd `dashboard.service`) — runtime only, not the authorized dev worktree |

Production may use **byte-deploy** (mixed bytes on disk ≠ single Git `HEAD`). Personally verified GOLDEN chart behavior is documented in [HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217.md](HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217.md). Consolidated Git aligns GOLDEN HTML template strings; surrounding modules follow recovery foundation unless separately deployed.

Production deployment, restart, and REAL arming require **separate explicit operator approval** ([AGENTS.md](../../AGENTS.md), [DASHBOARD_RESTART.md](../../DASHBOARD_RESTART.md)).

---

## 4. Architecture documentation entry points

| Topic | Document |
|-------|-----------|
| Architecture index | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Legacy → modular map | [MIGRATION_MAP.md](MIGRATION_MAP.md) |
| Bridge inventory | [LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md) |
| Workspace layout | [WORKSPACE_ORGANIZATION.md](WORKSPACE_ORGANIZATION.md), [TARGET_DIRECTORY_TREE.md](TARGET_DIRECTORY_TREE.md) |
| Calculator / parity reference commit | `599d08ef` — [LINEAGE.md](LINEAGE.md) (not the consolidated trading tip) |
| Direction | [DIRECTION_SUPPORT_CONTRACT.md](DIRECTION_SUPPORT_CONTRACT.md) |
| Phase acceptance (historical) | `PHASE_*_VERIFICATION.md`, `PHASE_*_ACCEPTANCE.md` under `docs/hlm_v2/` |

### Interface ownership (prefer over missing `components/*.md` stubs)

| Domain | Doc |
|--------|-----|
| Trading manager | [TRADING_MANAGER_INTERFACE_OWNERSHIP.md](TRADING_MANAGER_INTERFACE_OWNERSHIP.md), `src/hlm/core/trading_manager/README.md` |
| State machine | [STATE_MACHINE_INTERFACE_OWNERSHIP.md](STATE_MACHINE_INTERFACE_OWNERSHIP.md), [components/state_machine.md](components/state_machine.md) |
| Execution | [EXECUTION_INTERFACE_OWNERSHIP.md](EXECUTION_INTERFACE_OWNERSHIP.md), `src/hlm/execution/README.md` |
| Safety | [SAFETY_INTERFACE_OWNERSHIP.md](SAFETY_INTERFACE_OWNERSHIP.md) |
| Positions / PA | [POSITION_INTERFACE_OWNERSHIP.md](POSITION_INTERFACE_OWNERSHIP.md) |
| Reconciliation | [RECONCILIATION_INTERFACE_OWNERSHIP.md](RECONCILIATION_INTERFACE_OWNERSHIP.md) |
| Accounting | [ACCOUNTING_INTERFACE_OWNERSHIP.md](ACCOUNTING_INTERFACE_OWNERSHIP.md) |
| Persistence | [PERSISTENCE_INTERFACE_OWNERSHIP.md](PERSISTENCE_INTERFACE_OWNERSHIP.md), `src/hlm/persistence/README.md` |
| Chart / lines | [CHART_LINE_MANAGER_INTERFACE_OWNERSHIP.md](CHART_LINE_MANAGER_INTERFACE_OWNERSHIP.md), `src/hlm/chart/README.md` |
| REST / WebSocket | [REST_INTERFACE_OWNERSHIP.md](REST_INTERFACE_OWNERSHIP.md), [WEBSOCKET_INTERFACE_OWNERSHIP.md](WEBSOCKET_INTERFACE_OWNERSHIP.md) |

---

## 5. Project navigation

### Dashboard and charts

| Area | Location |
|------|-----------|
| Page template | `dashboard/templates/research_charts.html` |
| Chart / HLM UI JS | `dashboard/static/js/research/research_charts.js`, `hlm_hedge_manager_v1.js`, `hlm_safe_reset_client_v1.js` |
| JS unit tests | `dashboard/static/js/research/tests/` (e.g. preview mutation lifecycle) |
| Flask app | `dashboard/app.py` |
| HLM HTTP API router | `dashboard/research_charts/api.py` (`build_router`) — route definitions in module |
| Operator REAL / hedge UI | GOLDEN baseline doc; trace client `hlm_execution_trace_client_v1.js` |

### Dashboard ↔ HLM integration (runtime modules)

Authoritative orchestration lives under **`dashboard/research_charts/hlm_*.py`** bridging UI, worker, and exchange. See [LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md) for LEG-* rows. High-traffic integration examples:

- Entry / REAL START: `hlm_live_service_v1`, `hlm_live_real_start_state_v1`, `hlm_live_real_clean_start_v1`, `hlm_hedge_service_v1`
- Worker: `hlm_autonomous_worker_v1`, `hlm_live_real_worker_bridge_v1`
- Coordinator / exits: `hlm_live_exit_order_coordination_v1`, `hlm_live_rehedge_coordination_v1`, `hlm_trade_coordinator_v1` (+ `src/hlm/core/trading_manager/`)
- Chart binding: `hlm_live_real_chart_order_adapter_v1`, `hlm_order_exchange_lifecycle_integration_v1`, `hlm_v2_chart_line_dashboard_integration_v1`
- Exchange execution: `hlm_live_real_execution_v1`, shims under `hlm_*_runtime_shim_v1`
- Prepare / preview: `hlm_live_order_prepare_v1`, `hlm_live_preview_sync_v1`, `hlm_live_transfer_v1`

Modular bodies: **`src/hlm/`** per [MIGRATION_MAP.md](MIGRATION_MAP.md).

### Modular HLM trading core (`src/hlm/`)

| Package | README |
|---------|--------|
| Strategy (hedge, partial TP, rehedge, close rest, entry, BE) | `src/hlm/strategy/**/README.md` |
| Core (models, events, commands, direction) | `src/hlm/core/**/README.md` |
| Exchange (Bybit REST/WS) | `src/hlm/exchange/bybit/**/README.md` |
| Observability | `src/hlm/observability/README.md` |
| Architecture enforcement | `src/hlm/architecture/README.md` |

Trade retirement / flat lifecycle: `src/hlm/reconciliation/flat_position_lifecycle.py` and dashboard bridges (`hlm_live_flat_position_reconcile_v1`, worker retirement hooks).

### Exchange communication

Phase 2 acceptance: [PHASE_2_EXCHANGE_DEVELOPMENT_ACCEPTANCE.md](PHASE_2_EXCHANGE_DEVELOPMENT_ACCEPTANCE.md). Implementation split between `src/hlm/exchange/` and dashboard WS/REST modules (`hlm_private_ws_service_v1`, `hlm_worker_ws_v1`, bundle readers).

### Logging and observability

| Mechanism | Location / env |
|-----------|----------------|
| **Canonical execution audit** | `dashboard/research_charts/hlm_execution_trace_v1.py`, `HLM_EXECUTION_TRACE_MODE`, trace directory env vars (see module docstring) |
| **V2 component logs** | `src/hlm/observability/`, `HLM_OBSERVABILITY_LOG_ROOT` — [OBSERVABILITY.md](OBSERVABILITY.md) |
| **Tracing one trade** | Execution trace JSONL (order/intent lifecycle) + component logs at boundaries (coordinator, reconciliation, PA) + worker ledger artifacts under test tmp paths in pytest |

### Testing

Use **exchange-write isolation** for all automated runs:

```bash
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1
export HLM_TEST_ALLOW_EXCHANGE_MOCK=1
export HLM_TRADE_COORDINATOR_ENFORCEMENT=1
export HLM_AUDIT_READ_ONLY=1
unset HLM_LIVE_REAL_EXEC_DATA_DIR
export PYTHONPATH="$(pwd)/src:$(pwd)/dashboard:$(pwd):${POOLS_OB_DELTA_BOT_ROOT:-/home/telgenbuescher/projects/pools+ob+delta_bot}"
```

| Suite | Path / command |
|-------|----------------|
| Full HLM V2 | `python3 -m pytest tests/hlm_v2/ -q` |
| Nine-step LONG PRIMARY lifecycle | `tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py` |
| Recovery regressions (six modules) | `test_close_rest_cancel_pending_intent_finalize_v1`, `test_close_rest_rehedge_coordination_v1`, `test_tg5_partial_tp_close_rest_coordination_v1`, `test_hlm_order_exchange_lifecycle_terminal_chart_binding_v1`, `test_hlm_tg5_trade_retirement_correction_v1`, `test_hlm_tg5_trade_retirement_e2e_lifecycle_v1` |
| Coordinator / CR/RH | `dashboard/research_charts/tests/test_hlm_exit_order_coordination_v1.py`, `test_hlm_dynamic_rehedge_v1.py`, … |
| Mandatory legacy gates | `hedge_line_manager_v1/tools/hlm_v2_mandatory_legacy_regression_gates_v1.sh` |
| Architecture / layout | `tests/hlm_v2/test_architecture_import_graph.py`, `test_package_structure.py`, `test_workspace_layout.py` |
| GOLDEN byte manifest (six paths) | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_REAL_TRADING_BASELINE_PARTIALLY_PERSONALLY_VERIFIED_20261217/manifests/deploy_runtime_golden_six.sha256` |
| P1 fingerprint pytest | `tests/hlm_v2/test_p1_reset_perf_fingerprints_v1.py` (HTML expectations may lag GOLDEN template — see §6) |

Report pass/fail **per suite**; do not merge counts into a single misleading total.

---

## 6. Phase 3 verification at consolidated checkpoint (`5f932daa`)

Recorded at consolidation; re-run after each functional change.

| Gate | Result @ `5f932daa` |
|------|---------------------|
| `tests/hlm_v2/` | 781 passed, 5 skipped, **3 failed** |
| Six recovery modules | **20 passed** |
| Architecture + package structure | **18 passed** |
| Mandatory legacy gates script | **PASS** |
| Coordinator + CR/RH (coord + dynamic rehedge) | 18 passed, **1 failed** |
| GOLDEN six-path SHA256 (manual manifest) | **6/6 PASS** |
| Nine-step complete trading chain | **FAIL** — step **9** second productive REAL START (`AssertionError: no create side=Buy posts=[]`) |
| `test_p1_reset_perf_fingerprints_v1.py` | **2 failed** — stale expectations for HTML hash / cache-bust strings vs approved GOLDEN HTML |

**Not classified as functionally verified.**

### Remaining assignments (sequential)

1. GOLDEN HTML **test-reference** alignment (pytest expectations vs `72ef70cc…` template).
2. Second START — root-cause analysis and minimal correction (nine-step step 9).
3. Close Rest qty resize — `test_d_close_rest_qty_resized_when_short_changes`.
4. Complete lifecycle verification (nine-step pass end-to-end).
5. Production byte alignment and operator personal verification (separate approval).

Context for defects A–G: [KNOWN_DEFECTS_AND_PENDING.md](../../hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_REAL_TRADING_BASELINE_PARTIALLY_PERSONALLY_VERIFIED_20261217/KNOWN_DEFECTS_AND_PENDING.md).

---

## 7. Preserved A+B WIP (not on canonical tip)

Evaluate only during the relevant defect assignment; **do not** auto-merge.

| Location | Contents |
|----------|-----------|
| External mirror | `/home/telgenbuescher/backups/hlm_v2_consolidation_phase1_preserve_20261217/worktree_checkpoint_mirror/manifests/wip_ab_complete/` |
| Checkpoint | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CONSOLIDATION_PHASE1_PRESERVE_20261217/` |
| Blocked evidence | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG5_DEFECT_AB_BLOCKED_UNVERIFIED_20261217/` |
| Historical TG5 defect test | Preserved in Phase 1 manifests (`test_tg5_real_defect_regressions_v1.py`), not required on consolidated tip |

---

## 8. Mandatory sequential development workflow

1. Verify canonical repository, worktree, branch, and current `HEAD` (and remote if pushing).
2. Take **one** functional defect or **one** approved feature scope.
3. Establish root cause or approved requirements (read-only first where applicable).
4. Prepare the **smallest** implementation plan.
5. Obtain **explicit operator approval** (CONTROLLED mode).
6. Implement only the approved change — no scope expansion, no guard accumulation without demonstrated need.
7. Run focused verification (suites in §5 relevant to the change).
8. Commit (one functional scope), create **recovery tag**, push, verify `git ls-remote origin`.
9. Continue the next assignment from the **same** canonical branch lineage.

**Prohibited without explicit authorization:** autonomous recovery-branch development; unauthorized cherry-pick, reset, rebase, or baseline replacement; autonomous REAL experiments; production deploy/restart; new fallbacks/sync layers masking unexplained defects.

Preserve legitimate execution safety, order ownership, PA, persistence protections, and production direction restrictions ([Master_Prompt.md](../../src/hlm/Master_Prompt.md) — complexity control and functional preservation).

Git hooks and preflight: [GIT_WORKFLOW.md](GIT_WORKFLOW.md). HLM development is **only** on §10 targets below.

---

## 9. Related policies

- [AGENTS.md](../../AGENTS.md) — repo-wide stability, V2 section
- [GIT_WORKFLOW.md](GIT_WORKFLOW.md) — commits, tags, hooks
- [CODE_HYGIENE.md](CODE_HYGIENE.md), [LEGACY_RETIREMENT_POLICY.md](LEGACY_RETIREMENT_POLICY.md)
- [KNOWN_LEGACY_REGRESSION_BASELINE.md](KNOWN_LEGACY_REGRESSION_BASELINE.md) — historical legacy inventory (post-consolidation failures listed in §6 above)
- Cursor: `.cursor/rules/hlm-modular-v2-architecture.mdc`, `hlm-v2-code-hygiene.mdc`, `hlm-canonical-development-worktree.mdc`

---

## 10. Two-branch development ownership

| Branch | Scope | Worktree |
|--------|--------|----------|
| `feature/hlm-modular-v2-v1` | **Sole active HLM** trading logic, `dashboard/research_charts/hlm_*.py`, `src/hlm/**`, HLM tests, recovery tooling commits that touch HLM paths | `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |
| `feature/dashboard-research-charts-v2` | Dashboard shell, general chart UX, templates/static (incl. `research_charts.js` when not HLM-owned), pool/MC chart surfaces, non-HLM `api.py` routes | Separate branch checkout (optional dedicated worktree later) |

**Historical preservation (read-only):** `feature/hlm-unified-direction-integration-v1` @ `hlm-unified-direction-integration-dev` — commits only with explicit operator authorization for archival/documentation.

### HLM pre-commit guard paths

Preflight `staged` runs only when staged paths match prefixes in `hlm_canonical_development_preflight_v1.py` (`HLM_STAGED_PATH_PREFIXES`): e.g. `dashboard/research_charts/hlm_*`, `dashboard/static/js/research/hlm_*`, `hedge_line_manager_v1/`, `research/hlm_real/`. Paths such as `dashboard/templates/research_charts.html`, `dashboard/static/js/research/research_charts.js`, and `dashboard/research_charts/api.py` are **not** guarded unless they fall under those prefixes — dashboard-only commits can proceed without HLM worktree authorization when no HLM paths are staged.

### Cross-branch integration

Shared files (operator-approved merge only): `dashboard/research_charts/api.py`, HLM `?v=` lines in `dashboard/templates/research_charts.html`, `research_charts.js` / `hlm_hedge_manager_v1.js` when both sides change, preview-drag / preview-sync touchpoints. No autonomous cherry-picks from integration, TG25, or recovery experiments.

---

*Last updated: two-branch development organization on `feature/hlm-modular-v2-v1`. Update when canonical checkpoint, classification, or verification summary changes materially.*