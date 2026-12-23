# HLM SHORT P1C — drawing resolution + terminal cleanup correction

**Assignment:** `SHORT_P1C_DRAWING_RESOLUTION_AND_TERMINAL_CLEANUP_CORRECTION`  
**Coordination:** §5.11 · `SHORT_P1C_CORRECTION_COORDINATION_QA_PASS` @ `development-standards` `a7a5871`  
**Parent candidate:** R20 `c47bd4c8` (QA_PENDING — not superseded)  
**DEV_VERIFIED baseline (unchanged):** R19 `4973eb9a`  
**Status:** `SHORT_P1C_DRAWING_AND_CLEANUP_CORRECTED_QA_PENDING`

## Production scope (3)

- `hlm_live_drawing_ref_v1.py` — profile-parametric `resolve_preview_drag_target` for initial TP
- `coordinator_direction.py` + `hlm_direction_config_v1.py` — unblock `TRADE_EXIT_ORDER_CLEANUP`, `OPENING_HEDGE_CANCEL`

## Acceptance

- Scenario A: hedge filled → DL007 → both flat → `process_long_exit_order_cleanup_tick` with coordinator enforcement
- Scenario B: hedge unfilled → mock reconcile `cancel_open_hedge_orders` on opening hedge

## Mandatory regression

P1C tests + Step 2 (9) + §5.6 (19) + SHORT bundle (195) on correction HEAD.