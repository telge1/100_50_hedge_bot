# Architecture meta

## Purpose
Ownership, dependency rules, baselines, layout enforcement.

## Owned state
Baseline JSON metrics.

## Public interface
`validate_src_hlm_dependencies`, `package_structure`.

## Allowed dependencies
stdlib, data files.

## Forbidden dependencies
legacy runtime in this layer.

## Tests
`tests/hlm_v2/*`.

## Migration status
Phase 1a+; hygiene and retirement policy in `docs/hlm_v2/CODE_HYGIENE.md` and `LEGACY_RETIREMENT_INVENTORY.md`.

## Hygiene hooks
- `validate_src_hlm_dependencies` — modular import direction
- `src/hlm/architecture/data/*_baseline.json` — legacy graph and persistence writers (regenerate via `hlm_v2_regenerate_architecture_metrics_v1.py` only with documented intent)
