# HLM Central Engine P1F — Phase-Aware Min Notional

## Summary

- **`analyze_planned_q0_hedge_actions`** splits **START-gated** checks (configured preview lines) from **lifecycle-only** diagnostics (hypothetical `re_hedge_50`, etc.).
- **`planned_qty_exchange_ok`** / global `MIN_NOTIONAL_OR_QTY_RULES` use **start-gated** results only.
- Configured **`re_hedge_50`** below min notional → **`RE_HEDGE_BELOW_MIN_NOTIONAL`** + structured `re_hedge_notional_detail` (qty, ref, notional, min, min Q0 with re-hedge).
- **Reduce** paths unchanged (`is_opening=False`).
- **Runtime revalidation** on `prepare_line_order` for `hedge_open_50` / `re_hedge_50` at **trigger price** (no qty auto-increase).

## Modules

- `hlm_live_notional_phase_v1.py`
- Updates: `hlm_live_preflight_v1.py`, `hlm_live_readiness_v1.py`, `hlm_live_conditional_prepare_v1.py`

## Tests

`test_hlm_p1f_phase_aware_notional_v1.py` + P1D/P1E regression — **11 passed**.

## Browser target (Q0=200, 3 lines, no re-hedge)

After deploy: `planned_qty_exchange_ok` true; hypothetical re-hedge in `re_hedge_hypothetical` only.

## Status

`HLM_CENTRAL_ENGINE_P1F_PHASE_AWARE_NOTIONAL_READY_BROWSER_PENDING` (no production restart by Cursor).