# Core direction

## Purpose
Authoritative **LONG Primary** and **SHORT Primary** profiles: position indexes, order sides, reduce-only close sides, and preparation trigger directions. Mirrors `hlm_direction_config_v1` / `hlm_direction_ws_contract_v1` without session or I/O.

Signed operator price offsets (e.g. Close Rest %) are **not** inverted here — only trigger-direction rules.

## Owned state
None (pure functions and frozen profiles).

## Public interface
`require_primary_side`, `profile_for_side`, `DirectionProfile`, `LONG_PRIMARY_PROFILE`, `SHORT_PRIMARY_PROFILE`, planned `*_trigger_direction` helpers.

## Allowed dependencies
`dataclasses`, `enum` only within this package.

## Forbidden dependencies
REST, WebSocket, persistence, chart, execution, trading state, `research_charts`, `dashboard`.

## Tests
`tests/hlm_v2/test_direction_foundation.py` (mirrored equivalence vs legacy at `d24780d5`).

## Migration status
**Direction foundation extracted** — legacy `hlm_direction_config_v1` remains runtime source until consumer cutover slices.