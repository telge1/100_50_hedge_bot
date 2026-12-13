# HLM Modular V2 — code hygiene (binding)

Permanent policy to prevent obsolete files, duplicate implementations, and unowned compatibility layers from accumulating in the V2 lineage.

**Related:** [REPOSITORY_HYGIENE.md](REPOSITORY_HYGIENE.md), [GIT_WORKFLOW.md](GIT_WORKFLOW.md), [LEGACY_RETIREMENT_POLICY.md](LEGACY_RETIREMENT_POLICY.md), [LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md), [KNOWN_LEGACY_REGRESSION_BASELINE.md](KNOWN_LEGACY_REGRESSION_BASELINE.md), [OBSERVABILITY.md](OBSERVABILITY.md), `src/hlm/architecture/DEPENDENCY_RULES.md`.

## Mandatory principles

| Principle | Requirement |
|-----------|-------------|
| Documented responsibility | Every **active** application source file under `src/hlm/` and every legacy module targeted by `MIGRATION_MAP.md` must state its role in a component `README.md`, architecture map entry, or inventory row. |
| Single authority | Exactly **one** authoritative implementation per trading function (formula, state transition, execution path). |
| No permanent duplicates | Modular extraction must **not** leave two full copies of the same logic. Bridges are thin delegators only. |
| Wrapper retirement | Compatibility wrappers require explicit retirement criteria (see legacy retirement policy). |
| Temporary diagnostics | Debug or spike files need an **owner**, **expiry or merge condition**, and must not live under `src/hlm/` or `dashboard/research_charts/hlm_*.py` without inventory registration. |
| No abandoned attempts | Failed experiments move to verified archives or are deleted in the same migration phase—never left beside production paths. |
| Archives vs source | Historical recovery checkpoints, TG evidence, and one-off reports stay under `hedge_line_manager_v1/reports/recovery_checkpoints/` or `reports/`—not mixed into runtime import trees. |
| Simplify first | Prefer removing or narrowing legacy code over adding wrappers, adapters, or parallel abstractions. |

## Scope

| In scope | Out of scope (do not “clean” without operator task) |
|----------|-----------------------------------------------------|
| `src/hlm/**` | Frozen pool runtime (`stable-pool-runtime-browser-verified-20261202`) |
| `tests/hlm_v2/**` | Unrelated `research/` and backtest trees |
| Legacy `dashboard/research_charts/hlm_*.py` listed in migration map / inventory | Recovery checkpoint archives |
| V2 docs under `docs/hlm_v2/` | Git worktrees and branches (operator approval only) |

## Component migration hygiene

Each approved migration phase must satisfy the [10-step lifecycle](LEGACY_RETIREMENT_POLICY.md#mandatory-component-migration-lifecycle). A component is **not** fully migrated while duplicate implementations or undocumented bridges remain.

## Automated hygiene checks

Static and contract checks are **investigation candidates**, not automatic delete authorization. Account for dynamic imports, Flask routes, worker entrypoints, browser bundles, systemd units, and deployment scripts before removing anything.

### Established (run on V2 changes)

| Check | Mechanism |
|-------|-----------|
| Staged path / secret hygiene | `hlm_repository_hygiene_staged_v1.py` + `tests/hlm_v2/test_repository_hygiene_protection.py` |
| `src/hlm` dependency direction | `hlm.architecture.dependencies.validate_src_hlm_dependencies` — `tests/hlm_v2/test_architecture_contracts.py` |
| Legacy mutual-import regression | `scan_legacy_mutual_imports` vs `legacy_mutual_imports_baseline.json` |
| Persistence writer inventory | `persistence_writers_baseline.json` stability test |
| Package layout and README sections | `tests/hlm_v2/test_package_structure.py`, `test_workspace_layout.py` |
| State-machine / coordinator bridge allowlists | Architecture contract tests |
| Equivalence after extraction | Component tests (e.g. legacy vs modular calculator) + listed legacy regressions |

### To run before migration checkpoints (manual / scripted)

| Check | Purpose | Notes |
|-------|---------|--------|
| Unused imports | Drift and dead code smell | `ruff check --select F401` on touched paths; fix only in scope of migration |
| Unreachable `hlm_*.py` modules | Orphan runtime files | Cross-check importers (`rg 'from \\.hlm_` / import graph); confirm not loaded by string |
| Unused functions/classes | Dead API surface | AST + reference search; exclude `__all__`, test-only hooks, route handlers |
| Duplicate implementation candidates | Two formulas / two SM derivations | Inventory column + human review; block merge if both are “authoritative” |
| Circular dependencies | Architecture rot | Legacy baseline + future `src/hlm` import graph as modular code grows |
| Obsolete compatibility wrappers | Bridges past retirement | `LEGACY_RETIREMENT_INVENTORY.md` status ≠ `retired` but zero callers |
| Unused configuration | Env / JSON cruft | Compare `config/` and dashboard env docs; do not delete production drop-ins |
| Temporary debug artifacts | `*_debug`, `*_scratch`, unmerged spikes | Must appear in inventory with cleanup condition or move to archive |
| Unnecessary root-level files | Workspace clutter | `test_workspace_layout.py`; new app entrypoints require architecture approval |

Regenerate lineage metrics only with intent (never to hide growth):

```bash
python3 hedge_line_manager_v1/tools/hlm_v2_regenerate_architecture_metrics_v1.py
```

Commit baseline updates in the **same** migration commit that explains the measured change.

## Architecture metrics (per migration)

Record **before and after** in the phase checkpoint (and optionally append a row to `reports/hlm_v2/`):

| Metric | Source |
|--------|--------|
| Active application files | Count `src/hlm/**/*.py` (excl. `__init__.py` only packages) + migrated legacy modules still imported |
| Application lines of code | `cloc` or `wc` on same set—use consistent definition per phase |
| Internal dependency edges | `architecture_metrics_baseline.json` → `internal_dependency_edges` (legacy graph @ reference commit) |
| Circular dependency groups | `mutual_import_pair_count` / pair list |
| Legacy dependencies | `validate_src_hlm_dependencies` violations; bridge allowlists |
| Persistence writers | `save_real_session_callers` in baseline JSON |
| Exchange execution call sites | `hlm_live_real_execution_references` in baseline JSON |
| Duplicate implementation candidates | Inventory rows with `migration_status` bridging two bodies |
| Retired modules | Inventory rows with `migration_status: retired` |
| Regression test results | `tests/hlm_v2/` + mandatory gates listed in checkpoint |

Do **not** silently rebaseline metrics to hide new mutual imports, writers, or duplicate calculators.

## Enforcement

- Cursor: `.cursor/rules/hlm-v2-code-hygiene.mdc`
- Architecture: `.cursor/rules/hlm-modular-v2-architecture.mdc`
- Agents: `AGENTS.md` (HLM Modular V2 section)

Violations block merge readiness for V2 work: add inventory rows, shrink duplicates, or get operator approval for a time-boxed exception documented in the checkpoint.