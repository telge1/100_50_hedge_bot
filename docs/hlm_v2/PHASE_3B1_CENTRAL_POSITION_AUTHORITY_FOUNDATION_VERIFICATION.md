# Phase 3b.1 — Central Position Authority Foundation

**Verdict:** `HLM_MODULAR_V2_PHASE3B1_CENTRAL_POSITION_AUTHORITY_FOUNDATION_DEV_VERIFIED`

**Branch:** `feature/hlm-modular-v2-v1`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Delivered

- `src/hlm/positions/` — REST ingest core, evidence binding, V2 `PositionsReadResult` adapter, role mapping, defensive access.
- Deterministic tests: `test_position_authority_foundation.py`, `test_position_authority_legacy_parity.py`.
- Ownership: `POSITION_INTERFACE_OWNERSHIP.md`; migration map + inventory (`LEG-026`).

## Out of scope (preserved)

No worker / integration cutover, state machine, trading manager, accounting, chart, production deploy, exchange writes, TG25 code changes, pool changes.

## Regression gates

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **388 passed** (+14 position authority) |
| Legacy 49-case (5 modules, `src` on `PYTHONPATH`) | **49 passed** |
| Legacy 62 bundle (4 modules + P6E gate, with / without `src`) | **18 passed** each |
| `test_position_authority_legacy_parity.py` | **2 passed** |

Environment: `POOLS_OB_DELTA_BOT_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot`; `PYTHONPATH` per `KNOWN_LEGACY_REGRESSION_BASELINE.md`.

**STOP** — no Phase 3b.2 consumer wiring without operator authorization.