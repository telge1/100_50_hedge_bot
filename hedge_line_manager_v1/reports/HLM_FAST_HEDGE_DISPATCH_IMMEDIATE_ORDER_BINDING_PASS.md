# HLM_FAST_HEDGE_DISPATCH_IMMEDIATE_ORDER_BINDING_PASS

**Baseline:** `stable-hlm-real-hedge-create-amend-partial-tp-create-verified-20261205`  
**Prior measured fill → hedge create:** 6948 ms (audit `autonomous_fill_timing`)

## Changes (no new architecture)

### 1. Priority fill hot path — flat reconcile deferral

When `can_skip_flat_reconcile_on_priority_confirmed_long()` is true (WS priority wake, `promoted_long_qty > 0`, REAL session active, flat reconcile still *needed* by status but **ineligible** because position is not flat), the worker skips `reconcile_flat_position_lifecycle_session` REST snapshot (~1158 ms in baseline). Flat lifecycle still runs on background periodic reconcile when the book is actually flat.

### 2. Hedge dispatch timing + duplicate REST avoidance

- `HedgeExecutionTiming.intervals_ms` — non-overlapping spans between ordered marks.
- `submit_line_order` wall-clock marks: setup lock, freshness/position read (or skip), payload build, HTTP create, exchange confirm, overlay binding, persist.
- Priority `hedge_dispatch_only` passes `priority_hedge_dispatch`, `confirmed_long_qty`, reused `open_orders`, and shared `_hedge_exec_timing` — avoids redundant `reconcile_exchange_snapshot()` on the hot path.

### 3. Client REAL hedge binding (existing refresh)

On first confirmed `order_id` in `order_map` for hedge open, `applyRealSessionClientFlags` mirrors REAL entry start: bump overlay generation, `refreshRealState({ full: true })`, then `__researchRefreshOverlays` — no new pollers.

## Verification (read-only CI / fake exchange)

| Check | Result |
|-------|--------|
| `test_priority_ws_e2e_single_hedge_create` | PASS — flat skipped, single hedge, `position_read_skipped` timing |
| `test_can_skip_flat_reconcile_on_priority_confirmed_long` | PASS |
| HLM p1hfld / p1hfe / p1hec subset | see pytest log in commit |

## Timing comparison

| Segment | Baseline (REAL audit) | Expected after deploy |
|---------|----------------------|------------------------|
| Flat reconcile on priority fill | ~1158 ms REST + blocked | **0 ms** (deferred skip) |
| Hedge worker position read in `submit_line_order` | duplicate REST | **skipped** when priority dispatch |
| Fill → hedge create | 6948 ms | **not re-measured live** until approved REAL cycle |

**Status:** `HLM_FAST_HEDGE_DISPATCH_IMMEDIATE_ORDER_BINDING_PASS` for code + regression tests. Live 1–2 s target requires post-deploy `autonomous_fill_timing` + `hedge_line_timing` audit (no exchange writes from Cursor).

## Protected (unchanged)

Trading box, realtime drag, auto price sync, drawing ownership lifecycle, native hedge amend, partial TP **create**. Partial TP amend **BLOCKED**. Close Rest / Re-Hedge / Combined BE off.