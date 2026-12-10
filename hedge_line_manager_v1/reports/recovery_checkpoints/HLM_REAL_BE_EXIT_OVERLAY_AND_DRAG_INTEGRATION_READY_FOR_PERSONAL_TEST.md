# HLM_REAL_BE_EXIT_OVERLAY_AND_DRAG_INTEGRATION_READY_FOR_PERSONAL_TEST

**Base production:** `8568cae4b79be68e499a3de15c73ffd788a00e58`  
**Scope:** REAL confirmed trading-stop persistence → canonical chart overlays → REAL panel → native per-leg drag (mocked transport validation only).

## Confirmed exit-leg persistence correction

- New `hlm_live_real_exit_leg_v1.py` binds each leg independently after trading-stop submit:
  - Requested normalized price (prep body `takeProfit` / `stopLoss`)
  - REST-confirmed price from `reconcile_positions` (`takeProfit` idx 1, `stopLoss` idx 2)
  - Distinct `confirmation_status` (`exchange_confirmed` vs `api_ack_pending_rest` vs `unresolved`)
  - No invented order IDs for position-level trading stops
  - Partial success retains confirmed leg; does not wipe sibling bindings
- `record_applied_exit_revision` only when **all required legs** for the current position snapshot are exchange-confirmed.
- Worker bridge uses `merge_worker_exit_legs` (no empty-dict overwrite of confirmed sibling legs).

## REAL overlay payload example (trade generation 9 shape)

```json
[
  {
    "id": "hlm-exit:hlm-dogeusdt-tg9:short_entry_real",
    "price": 0.04842,
    "metadata": {
      "hlm_exit_kind": "short_entry_real",
      "owner": "HLM_REAL",
      "position_qty": "250",
      "entry_avg": "0.04842",
      "draggable": false
    }
  },
  {
    "id": "hlm-exit:hlm-dogeusdt-tg9:combined_be",
    "metadata": { "hlm_exit_kind": "combined_be", "draggable": false, "owner": "HLM_REAL" }
  },
  {
    "id": "hlm-exit:hlm-dogeusdt-tg9:long_tp",
    "price": 0.0486,
    "metadata": {
      "hlm_exit_kind": "long_tp",
      "position_idx": 1,
      "draggable": true,
      "confirmation_status": "exchange_confirmed"
    }
  },
  {
    "id": "hlm-exit:hlm-dogeusdt-tg9:short_sl",
    "price": 0.04858,
    "metadata": {
      "hlm_exit_kind": "short_sl",
      "position_idx": 2,
      "draggable": true,
      "confirmation_status": "exchange_confirmed"
    }
  }
]
```

## REAL status payload example (panel fields)

```json
{
  "combined_be": { "price": "0.04858017", "calculation_status": "ok", "calculated_at": "real" },
  "pnl": { "break_even": "0.04858017" },
  "exit_levels": {
    "exit_status": "REAL",
    "exit_phase": "dynamic",
    "long_tp_price": "0.04860",
    "short_sl_price": "0.04858"
  },
  "exit_orders": {
    "schema": "hlm_real_exit_legs_v1",
    "legs": {
      "long_tp": { "confirmed_price": "0.04860", "exchange_confirmed": true, "position_idx": 1 },
      "short_sl": { "confirmed_price": "0.04858", "exchange_confirmed": true, "position_idx": 2 }
    }
  }
}
```

## Native drag evidence (mock transport)

- `submit_trading_stop_prep` posts with `positionIdx` **1** for long TP and **2** for short SL independently.
- Amending long TP leaves short SL unchanged on the mock book (verified in `test_independent_native_exit_drag_paths`).
- Chart drag routing remains `handle_exit_chart_event` → `live_real_exit_drag` → `execute_exit_drag` (unchanged architecture).

## Focused test results

```
pytest research_charts/tests/test_hlm_real_be_exit_overlay_integration_v1.py \
       research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py -q
18 passed
```

## Remaining limitations

- REST trading-stop confirmation depends on canonical `reconcile_positions` during worker/sync; if REST read fails, legs stay `api_ack_pending_rest` and **do not** render as draggable active orders.
- Combined BE display uses worker/accounting math from confirmed snapshot (not exchange break-even field).
- No browser E2E in this checkpoint (mocked transport + unit/integration only).
- Personal production trade generation 9 replay requires active REAL session + instrument meta on the host (not exercised against live Bybit in this patch).