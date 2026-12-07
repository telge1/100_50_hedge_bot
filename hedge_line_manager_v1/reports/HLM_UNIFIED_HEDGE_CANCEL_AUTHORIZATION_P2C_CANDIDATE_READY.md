# HLM_UNIFIED_HEDGE_CANCEL_AUTHORIZATION_P2C_CANDIDATE_READY

**Branch:** `feature/hlm-state-machine-p2`  
**Basis:** `56e89170` (P2B central data integration)  
**Status:** `HLM_UNIFIED_HEDGE_CANCEL_AUTHORIZATION_P2C_CANDIDATE_READY` (development checkpoint — not deployment-approved)

## Summary

Single **write-boundary authorization** for automatic opening-hedge cancel on long exit. Position Authority supplies facts; `hlm_hedge_cancel_authorization_v1` decides; `execute_open_hedge_cancel_batch` rejects writes without a valid generation-scoped authorization token.

P1C: REST flat alone is not exit authority; accounting=0 alone never authorizes cancel; `ENTRY_POSITION_FLAT_RECONCILED` is not required before cancel when full exit evidence + validated REST long=0 exist.

## Position Authority fixes (P2B carry-over)

| ID | Change |
|----|--------|
| A | Worker WS uses `resolve_trade_generation_for_live_setup` + `-live` setup id |
| B | Per-leg WS hints with `long_qty_explicit_zero` vs unknown qty |
| C | `observation_timestamp` / `received_timestamp` on leg hints; stale leg obs ignored |
| D | `update_leg` updates one leg only; other leg preserved |
| E | Hint bundles remain `freshness=hint_only` (never masquerade as REST fresh) |

## Cancel policy (`evaluate_opening_hedge_cancel_authorization`)

Requires:

- Symbol + `live_setup_id` + `trade_generation` match
- Validated REST long=0 (`source=rest_position_snapshot`, `data_validity=valid`, `freshness=fresh`)
- Generation-scoped **full** long-exit evidence (WS Sell idx=1 and/or REST history recovery via `recover_long_exit_evidence_for_hlm`)
- REST snapshot observation time not before exit evidence
- Prior confirmed long qty on evidence
- Owned opening-hedge orders in cancel plan

Never authorizes on: accounting-only, transport failure, hints-only, partial exit, wrong generation, missing open-order ownership.

## Integrated paths

| Path | Integration |
|------|-------------|
| `process_p1hfg_tick` | Policy before batch; STALE bypass only when full exit evidence (incl. REST recovery hook) |
| `process_rehedge_coordination_tick_v1` | Policy replaces accounting-long≤0 cancel; no writes without auth |
| `execute_open_hedge_cancel_batch` | Mandatory `hedge_cancel_authorization` at write boundary |

## Exit evidence

- `hlm_long_exit_evidence_v1` — WS fills (worker `_try_apply` Sell idx=1) + REST recovery dedupe by `exec_id`

## Trace

`trace_hedge_cancel_authorization_decision` — source path, authority bundle, exit evidence, allow/block reason, pending orders (passive).

## Regression

| Metric | Before P2C | After P2C |
|--------|------------|-----------|
| Bundle | 303 passed | **315 passed** (+12 P2C tests) |

## Commit

`6f76b60d1cc9ae1a0aeb69a1a07686a402444968` — P2C unified hedge cancel authorization (315 passed)*