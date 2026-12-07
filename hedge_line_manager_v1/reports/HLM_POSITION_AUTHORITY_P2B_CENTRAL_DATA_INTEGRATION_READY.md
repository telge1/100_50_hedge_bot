# HLM_POSITION_AUTHORITY_P2B_CENTRAL_DATA_INTEGRATION_READY

**Branch:** `feature/hlm-state-machine-p2`  
**Baseline docs:** `5e5a23e0` (P2A integrity verified)  
**Status:** `HLM_POSITION_AUTHORITY_P2B_CENTRAL_DATA_INTEGRATION_READY` (development checkpoint — not deployment-approved)

## Summary

Position Authority is wired as the **single evidence aggregation path** across productive HLM reconcile flows. REST reads remain transport-strict; consumers reuse existing `reconcile_positions` results (no extra REST for Authority). Legacy trading decisions are unchanged; REST-observed flat is not authoritative long exit.

## Data fixes (P2A residuals A–F)

| ID | Fix |
|----|-----|
| A | Symbol-bound list with only foreign rows → `wrong_symbol_rows` (fail-closed, not false flat) |
| B | Dict bundle requires `long`/`short` as lists; `null`/missing invalid (no `or []` flat) |
| C | `observation_timestamp` + `received_timestamp` on strict read; Authority orders on observation time |
| D | `fetch_positions_read_result` uses request-local `_get_with_outcome` (parallel-safe) |
| E | Test doubles require `hlm_test_positions_double` (override alone insufficient) |
| F | `fetch_positions()` legacy `[]` on failure unchanged |

## Flow

```text
Exchange REST/WS
  → read_positions_for_symbol / worker WS
  → reconcile_positions (existing, no duplicate REST)
  → normalize_reconcile_positions_bundle (once per reconcile)
  → ingest_rest_reconcile | ingest_position_hints
  → position_authority bundle on consumer output
  → legacy trading functions (unchanged semantics)
```

## Authority consumers

| Function / path | Authority update | REST reuse |
|-----------------|------------------|------------|
| `resolve_long_position_for_hedge_tick` | Always attaches bundle; hints on fast long; single normalize on REST | Existing executor reconcile only |
| `reconcile_pending_entry_session` | After entry REST probe / promotion | Same `reconcile_positions` call |
| `reconcile_owned_session` | After periodic probe or priority WS hint | No extra probe on priority confirmed long |
| `process_real_worker_tick` | Propagates WS `position_authority` from engine ingest | No added REST |
| `HlmWorkerEngine._ingest_position` | Hint-only ingest per WS position row | No REST |
| `hlm_live_flat_position_lifecycle_session` | Unchanged bundle pass-through via snapshot prefetch | Caller-supplied bundles |

## Legacy position sources still used

- Session fill proof (`session_implies_confirmed_long_fill`) for cancel gating  
- Pending entry manual long row scan for promotion (parallel to Authority attachment)  
- Accounting ledger (`HlmAccountingState`) — independent of Authority  
- Flat lifecycle snapshot `_qty_sizes` when bundles passed explicitly  

## Redundant normalization removed

- `resolve_long_position_for_hedge_tick`: second `normalize_reconcile_positions_bundle` after ingest → single pass via `hlm_position_authority_integration_v1.update_position_authority_from_reconcile`

## Trading decisions unchanged (explicit)

- Hedge cancel allow/block matrix unchanged  
- Entry promotion / terminal probes unchanged  
- No REST-flat authoritative exit; `long_exit_authoritative` remains false  

## Regression

| Metric | Before P2B | After P2B |
|--------|------------|-----------|
| Bundle tests | 291 passed | **303 passed** (+12 P2B integration) |
| Extra REST on priority WS long fast path | 0 | **0** (verified test) |

## Key modules

- `hlm_position_authority_integration_v1.py` — central reconcile/hint helpers  
- `hlm_position_authority_v1.py` — `ingest_position_hints`, timestamp / normalized ingest  
- `fixed_cycle_hedge_bot/order_manager.py` — `_get_with_outcome`  
- `hlm_reconcile_positions_normalize_v1.py` — wrong-symbol + strict dict legs  
- `hlm_positions_read_v1.py` — `hlm_test_positions_double` gate  

## Commit

`465d25df` — P2B central Position Authority integration (regression bundle: 303 passed)