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
Phase 1a live.
