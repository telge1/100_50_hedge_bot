# TG34-C — native exit drag dispatch (READ_ONLY RCA)

**Baseline:** `50ff9757` · **No C implementation in this commit.**

## Chart gesture routing (verified in test)

`handle_exit_chart_event` (`hlm_exit_service_v1.py` ~898–979) for `long_tp` / `short_sl`:

1. Updates local `exit_state` (optimistic) via `save_exit_state`.
2. When `real_session_active`, calls `live_real_exit_drag` → `HlmLiveRealSession.execute_exit_drag`.
3. Does **not** use `initial_long_tp_operator` (blocked when `dynamic_exits_armed`).

After partial TP fill with `dynamic_exits_armed` true, both legs reach `live_real_exit_drag` (see `test_chart_exit_drag_routes_both_legs_after_partial_tp`).

## LONG TP dispatch root cause (post–partial TP, dynamic phase)

**Not a chart routing defect.** Gesture routes to `execute_exit_drag` → `real_executor.execute_exit_drag` → `build_e1_full_long_tp_trading_stop` (direct E1 path). Initial TP operator path is correctly excluded once `dynamic_exits_armed` is set.

Residual risk (out of A/B scope): optimistic `exit_state` write before exchange confirm in `handle_exit_chart_event` (~965) can desync chart on exchange failure (existing TG28-B2 behavior).

## SHORT SL dispatch root cause

**Exchange prep fails when REST reconcile reports `short_qty <= 0` at drag time**, even if session accounting still shows an open short:

- `execute_exit_drag` (`hlm_live_real_session_v1.py`) loads qty from `reconcile_positions` / `_qtys_from_reconcile`.
- `real_executor.execute_exit_drag` (`real_executor.py` ~603–608) calls `build_e2_full_short_sl_trading_stop(short_qty=...)`.
- `build_e2` (`hlm_exit_trading_stop_v1.py` ~82–83) returns `ok: False`, `error: short_size_zero` when `short_qty <= 0`.

This matches post–partial TP / REST lag / PA mismatch scenarios (TG34 repro class). Worker automatic sync also skips `short_sl` when `accounting.short_qty <= 0` (`hlm_live_real_exit_sync_v1.py` ~184) — **intentional**; operator drag must not rely on removing that guard.

**Proposed fix class (separate approval):** use confirmed accounting/session short qty for E2 drag when REST reconcile is flat but economics still show short, without weakening `dynamic_exits_armed` ownership checks.