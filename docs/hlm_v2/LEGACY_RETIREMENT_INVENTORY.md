# HLM Modular V2 — legacy retirement inventory

Living register of legacy modules, bridges, and duplicate candidates. Update in the same commit as migration or retirement work.

**Policy:** [LEGACY_RETIREMENT_POLICY.md](LEGACY_RETIREMENT_POLICY.md)

## Status values

| Status | Meaning |
|--------|---------|
| `planned` | Target path known; no modular body yet |
| `extracted_bridge` | Modular authoritative; legacy thin wrapper remains |
| `callers_migrating` | Some importers switched to `hlm.*` |
| `retirement_pending` | Zero duplicate body; awaiting removal commit |
| `retired` | Legacy path removed or archived; replacement only |
| `archive_only` | Not runtime; checkpoint or historical reference |

## Inventory

| ID | File / component | Current responsibility | Active callers (summary) | Replacement component | Migration status | Removal prerequisites | Verification evidence | Retirement commit |
|----|------------------|------------------------|--------------------------|------------------------|------------------|----------------------|-------------------------|-------------------|
| LEG-001 | `dashboard/research_charts/hlm_combined_be_v1.py` | Legacy import path; type adapter + `sys.path` bootstrap to `src/hlm` | Many `hlm_*` modules and tests import `compute_combined_be` / primitives; `hlm_expected_exit_pnl_v1` uses `_FC`, `_ZERO` | `src/hlm/strategy/break_even/` | `extracted_bridge` | All callers import `hlm.strategy.break_even`; production `PYTHONPATH` or packaging includes `src`; private constants moved or re-exported from modular API; `test_hlm_p5a_combined_be_v1.py` green | Checkpoint `HLM_MODULAR_V2_PHASE1B1_BREAK_EVEN_20261213`; `tests/hlm_v2/test_break_even_calculator.py` (7); P5A + mandatory gates PASS on V2 and `599d08ef` | — |
| LEG-002 | `dashboard/research_charts/hlm_central_state_snapshot_v1.py` (+ lifecycle helpers) | S0–S10 snapshot derivation (authoritative today) | State machine facade, worker, chart sync | `src/hlm/core/state_machine/` (extraction TBD) | `planned` | Modular extraction + equivalence tests; facade allowlist updated | `tests/hlm_v2/test_state_machine_equivalence.py` (partial) | — |
| LEG-003 | `src/hlm/core/state_machine/facade.py` | Bridge: `TradingStateMachineFacade` → legacy snapshot modules | `tests/hlm_v2`, future trading manager | In-package state machine (future) | `extracted_bridge` | Legacy snapshot logic moved or fully delegated; no second SM | Architecture contract tests | — |
| LEG-004 | `src/hlm/core/trading_manager/coordinator_facade.py` | Bridge to `hlm_trade_coordinator_v1` | V2 trading manager placeholder | `src/hlm/core/trading_manager/` (full orchestration) | `extracted_bridge` | Coordinator logic migrated; allowlist in `dependencies.py` updated | `test_architecture_contracts.py` | — |
| LEG-005 | `dashboard/research_charts/hlm_trade_coordinator_v1.py` | Trade coordinator enforcement | Worker, autonomous paths, separation tests | `src/hlm/core/trading_manager/` | `planned` | Phase 2 migration per `MIGRATION_MAP.md` | P6E / coordinator enforcement regressions | — |
| LEG-006 | `dashboard/research_charts/hlm_live_real_execution_v1.py` | Exchange write egress (authoritative) | Execution chain across live REAL | `src/hlm/execution/` | `planned` | Single write port; no new REST in strategy/SM | Deployment regression bundle (exchange guarded) | — |
| LEG-007 | `dashboard/research_charts/hlm_live_real_store_v1.py` | `save_real_session` persistence | Live store callers per baseline JSON | `src/hlm/persistence/` | `planned` | Writer inventory unchanged or reduced with intent | `persistence_writers_baseline.json` test | — |
| LEG-008 | `dashboard/research_charts/hlm_live_preview_sync_v1.py` | Preview sync (session writes) | Chart / preview paths | `src/hlm/preview/` | `planned` | Session writes removed from preview path per phase 5 map | Preview regression subset | — |
| LEG-009 | `src/hlm/strategy/{entry,partial_tp,close_rest,rehedge}/` | README placeholders only | None | Future calculators per phase | `planned` | No duplicate `hlm_*.py` bodies alongside placeholders | `test_package_structure.py` | — |
| LEG-010 | `dashboard/research_charts/hlm_hedge_targets_v1.py` | Legacy import path; F2/F4/G1/snapshot helpers; re-exports F1 + `round_qty` from modular | `hlm_hedge_lifecycle_v1`, `hlm_live_qty_state_v1`, coordinator, many live modules | `src/hlm/strategy/hedge/` (F1); other formulas future phases | `extracted_bridge` | F1 callers use `hlm.strategy.hedge`; F2+ migrated or intentionally left; `PYTHONPATH`/packaging includes `src` | Phase 1b.2 checkpoint; `test_hedge_calculator.py`; P3 + verified hedge create regressions | — |

## Duplicate implementation candidates

Rows to watch—**must not** reach `retired` on the modular side while a full legacy body still exists.

| ID | Candidate A | Candidate B | Owner decision |
|----|-------------|-------------|----------------|
| DUP-001 | `hlm_combined_be_v1.py` (bridge) | `strategy/break_even/calculator.py` | **Resolved:** calculator authoritative; bridge only (LEG-001) |
| DUP-002 | `hlm_hedge_targets_v1.py` F1 body (removed) | `strategy/hedge/calculator.py` | **Resolved:** F1 + `round_qty` modular; legacy retains F2/F4/G1 only (LEG-010) |

## How to add a row

1. Assign next `LEG-###` ID.
2. Fill all columns; link checkpoint path in verification column when available.
3. Reference the ID in the migration commit message and recovery `CHECKPOINT.md`.
4. Set `retirement commit` SHA when the legacy file is removed.

## Automated cross-checks (future)

Planned hygiene tooling may flag inventory drift (bridge file with non-delegating body, modular module with zero tests). Until then, reviewers update this file manually during each V2 PR.