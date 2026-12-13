# Dependency direction rules

## `src/hlm` layers (enforced by `validate_src_hlm_dependencies`)

1. **models** — no `research_charts` imports
2. **commands / events** — no legacy imports
3. **state_machine bridges** — allowlisted legacy modules only
4. **architecture** — no legacy imports

## Forbidden in V2 core

- Direct import of `hlm_live_real_execution_v1`, `hlm_canonical_order_manager_v1`, `hlm_autonomous_worker_v1` from `src/hlm` (except future `execution/` phase with explicit review)

## Legacy runtime (`dashboard/research_charts`)

- **43 mutual-import pairs** recorded in `data/legacy_mutual_imports_baseline.json`
- Architecture tests **fail on new pairs**; reductions are informational (xfail) until baseline is intentionally updated

## Allowed dependency flow (target)

```
events/commands → models → state_machine → trading_manager → execution → exchange adapters
                      ↘ persistence ↗
positions, accounting, reconciliation ← (read-only to strategy calculators)
```