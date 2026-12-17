# HLM V2 — LONG / SHORT primary direction contract

**Active development:** `feature/hlm-modular-v2-v1` — see [CANONICAL_SOURCE_AUTHORITY.md](CANONICAL_SOURCE_AUTHORITY.md).  
**Audit checkpoint:** direction audit on `feature/hlm-modular-v2-v1`  
**Canonical profile source (legacy, reusable):** `dashboard/research_charts/hlm_direction_config_v1.py`  
**Historical integration reference (read-only evidence):** `feature/hlm-unified-direction-integration-v1` @ `d24780d5`

## Purpose

One trading engine serves **LONG Primary** and **SHORT Primary** from shared abstractions. Direction is session metadata plus immutable profiles — not a second engine.

## Direction profiles

| Field | LONG Primary | SHORT Primary |
|-------|--------------|---------------|
| `primary_position_side` | `long` | `short` |
| `hedge_position_side` | `short` | `long` |
| `primary_position_idx` (Bybit linear) | 1 | 2 |
| `hedge_position_idx` | 2 | 1 |
| `primary_open_side` | Buy | Sell |
| `hedge_open_side` | Sell | Buy |
| Reduce-only close on hedge leg | Sell (close short) | Buy (close long) |
| Reduce-only close on remainder (Close Rest) | hedge short qty (long-primary) | hedge long qty (short-primary) |

Use `direction_profile_for_side(primary_side)` — do not scatter idx/side literals in new V2 code.

## Trigger direction (preparation contract)

From `hlm_direction_config_v1` (mirrored, not long-only):

| Action | LONG Primary | SHORT Primary |
|--------|--------------|---------------|
| Initial hedge open | `DIRECTION_DOWN` | `DIRECTION_UP` |
| Re-hedge | `DIRECTION_DOWN` | `DIRECTION_UP` |
| Partial hedge TP | `DIRECTION_DOWN` | `DIRECTION_UP` |
| Close Rest | `DIRECTION_UP` | `DIRECTION_DOWN` |

Signed price offsets follow the same mirror: positive/negative % semantics are relative to primary bias (`hlm_live_close_rest_offset_v1` / V2 `close_rest`).

## Session authority

- **Established primary:** `established_session_primary_side(session_doc)` — explicit `primary_side` on REAL session, else default `long`.
- **Immutability:** `primary_direction_change_blocker` when REAL active, lifecycle non-idle, or pinned preview.
- **Inference:** `primary_side_from_preview` / `is_short_primary_doc` for coordinator and prepare paths.

## Lifecycle mirroring (intent)

State transitions (S0–S10) must not assume long-primary entry naming only:

- LONG: `MAIN_LONG_OPEN` → hedge short → partial close short → re-hedge short → close rest short.
- SHORT: `MAIN_SHORT_OPEN` → hedge long → partial close long → re-hedge long → close rest long.

V2 state machine **currently delegates** to legacy `hlm_central_state_snapshot_v1` — mirroring is enforced in legacy + tests until extraction is direction-aware.

WS→REST confirmation (2b.5) binds `primary_side` on `WsRestConfirmationSession` and logs `DirectionProfile` positionIdx — same LONG/SHORT session authority as calculators.

## Exchange read/write mapping

- **Positions:** REST and private WS normalize `positionIdx` 1/2 → long/short legs (`src/hlm/exchange/bybit/`).
- **Orders:** preserve `positionIdx`, `side`, `triggerDirection` on snapshots — no Buy-only authoring in adapters.

## REAL and safety gates (binding until lifted)

- `SHORT_PRIMARY_NOT_IMPLEMENTED` on REAL START for short preview (`short_primary_start_blockers`).
- `SHORT_PRIMARY_UNSUPPORTED_PHASE` for listed coordinator actions (`short_primary_unsupported_coordinator_action`).
- `SHORT_PRIMARY_POSITION_AUTHORITY_UNSUPPORTED` in position authority contract.
- **SHORT REAL remains blocked** — audit does not change this.

## Strategy calculator parity (dev verified)

Shared formulas use **primary Q0** and **hedge leg qty** (not duplicate calculators). G1 gap: `emergency_hedge_gap_qty(primary, hedge)`; legacy bridge `emergency_hedge_qty(long, short)` preserves LONG-primary runtime. See `PHASE_LONG_SHORT_STRATEGY_PARITY_VERIFICATION.md` and `test_strategy_direction_parity.py`.

## Mandatory mirrored test rule (future phases)

Every trading-related V2 slice that touches entry, hedge, partial TP, re-hedge, close rest, BE, coordinator, preview, or chart semantics **must** include:

1. At least one **LONG Primary** case (baseline / `599d08ef` equivalence where applicable).
2. At least one **SHORT Primary** mirrored case using `SHORT_PRIMARY_DIRECTION` profile (qty, side, trigger, positionIdx).
3. Explicit assertion of **rejection** when `primary_side` conflicts with action (`PRIMARY_DIRECTION_CONFLICT`).
4. No new default-only `primary_side="long"` fixtures without a paired short-primary fixture or documented exception.

Legacy mirrors: `dashboard/research_charts/tests/test_hlm_short_primary_s*.py`, `test_hlm_unified_direction_ws_adapter_v1.py`, `test_hlm_partial_tp_reuse_v1.py` (mirrored trigger).

## Reuse without duplication

| Abstraction | Location | Reuse in V2 |
|-------------|----------|-------------|
| `DirectionProfile` | `src/hlm/core/direction/` (authoritative pure); legacy `hlm_direction_config_v1` for runtime until cutover |
| Qty resolution | `hlm_live_qty_state_v1` + V2 `strategy/entry`, `strategy/rehedge` | Extend with `primary_side`; do not fork formulas |
| Trigger helpers | `hlm_direction_config_v1` | Prepare/execution wrappers |
| WS position leg | `position_events.PHYSICAL_*_IDX` | Already shared |