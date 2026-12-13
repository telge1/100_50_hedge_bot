# Dependency direction rules

## Enforcement (Phase 1e.2+)

| Mechanism | Location |
|-----------|----------|
| AST import graph | `hlm.architecture.import_graph.validate_src_hlm_package` |
| Component policy | `hlm.architecture.policy` (`LAYER_RANK`, `LEGACY_BRIDGE_EXCEPTIONS`) |
| Legacy contract wrapper | `hlm.architecture.dependencies.validate_src_hlm_dependencies` |
| Regression | `tests/hlm_v2/test_architecture_import_graph.py`, `test_architecture_contracts.py` |
| Metrics snapshot | `architecture/data/v2_import_graph_snapshot.json` (does not replace `architecture_metrics_baseline.json` @ `599d08ef`) |

Static analysis covers module-level imports (including nested functions), relative and aliased imports, `TYPE_CHECKING` blocks, and constant `importlib.import_module("...")` strings. **Runtime/dynamic imports with non-literal modules are reported as unresolved — not silently ignored.**

## `src/hlm` layers

| Component | Rank | Legacy `research_charts` |
|-----------|------|--------------------------|
| `core.models` | 10 | **Forbidden** |
| `core.commands` / `core.events` | 20 | **Forbidden** |
| `strategy.*` calculators | 30 | **Forbidden** |
| `observability` / `architecture` | 40 | **Forbidden** |
| `core.state_machine` bridge | 50 | **Allowlist only** (`LEG-003`) |
| `core.trading_manager` bridge | 55 | **Allowlist only** (`LEG-004`) |

**Upward rule:** lower rank must not import higher rank (except same-component and documented `TYPE_CHECKING` exemptions).

## Calculator purity (`strategy/*/calculator.py`, `models.py`)

Forbidden targets include `research_charts`, `dashboard`, `hlm.observability`, orchestration (`core.state_machine`, `core.trading_manager`, commands/events), execution/persistence/preview, `logging`, `pathlib`, network clients.

**Approved:** same-package imports; `hlm.strategy.hedge.calculator` / `models` (shared numerics).

## Legacy bridges (explicit exceptions)

| Importer | Legacy module | Inventory |
|----------|---------------|-----------|
| `core/state_machine/facade.py` | `hlm_central_state_snapshot_v1`, `hlm_hedge_lifecycle_v1` | LEG-003 |
| `core/trading_manager/coordinator_facade.py` | `hlm_trade_coordinator_v1` | LEG-004 |

Globally forbidden legacy modules (any importer): `hlm_live_real_execution_v1`, `hlm_canonical_order_manager_v1`, `hlm_autonomous_worker_v1`.

## Legacy runtime (`dashboard/research_charts`)

- **43 mutual-import pairs** in `data/legacy_mutual_imports_baseline.json`
- New mutual pairs **fail** architecture contract tests

## Target dependency flow

```
events/commands → models → state_machine → trading_manager → execution → exchange adapters
                      ↘ persistence ↗
strategy calculators → (hedge numerics only) ; no orchestration imports
positions, accounting, reconciliation ← (read-only to strategy calculators)
```