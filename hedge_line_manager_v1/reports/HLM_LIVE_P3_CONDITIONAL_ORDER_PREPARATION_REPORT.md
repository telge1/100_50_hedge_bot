# HLM LIVE-P3 — Conditional Order Preparation Report

**Endstatus:** `HLM_LIVE_P3_ORDER_PREPARATION_IMPLEMENTED_EXECUTION_LOCKED`  
**Date:** 2026-12-01  
**Worktree:** `/home/telgenbuescher/projects/spread_hlm_live_dev` — **only**  
**Production / 3000 / 3001 / 3002:** unchanged — **no deploy, no commit, no push**

---

## 1. P2 Acceptance Gate

| Check | Result |
|-------|--------|
| P2 modules present + checkpoint | `hedge_line_manager_v1/reports/recovery_checkpoints/hlm_live_p2_implementation_checkpoint_20261201T120000Z/` |
| Extended acceptance tests | `test_hlm_live_p2_acceptance_v1.py` (5 tests) |
| Original P2 tests | `test_hlm_live_p2_v1.py` (4 tests) — updated for `prepared_orders` |
| SIM ledger unchanged on transfer | **PASS** (hash-stable) |
| No sim fills/BE in preview | **PASS** |
| Stale revision on drag | **PASS** |
| START blocked | **PASS** |
| `HLM_LIVE_ARMED` gate | **PASS** |
| Full browser P2 sign-off | **not claimed** |

---

## 2. Wiederverwendete kanonische Module

| Module | Use in P3 |
|--------|-----------|
| `hlm_hedge_targets_v1` | Q₀, 50 %, 25 pp, re-hedge gap qty |
| `hlm_hedge_schema_v1` | Action roles, trigger directions |
| `hlm_instrument_precision_v1` | Tick rounding |
| `hlm_order_ownership_v1` | `orderLinkId` prefix `hlm-setup:` |
| `hlm_exit_adapter_prepare_v1` | Combined TP full long |
| `hlm_exit_trading_stop_v1` | E1/E2 shapes |
| `hlm_exit_cancel_replace_v1` | CR phase enum for hedge-line plan |
| `hlm_exit_sync_v1` | Dynamic BE exit prepare (mock fills) |
| `hlm_live_gate_v1` | Execution lock |
| `orders_hlm_dev` (ref only) | Parameter alignment notes in `canonical_om_ref` |

No second exchange engine, qty engine, or accounting engine.

---

## 3. Neue Dateien (P3)

| File | Role |
|------|------|
| `hlm_live_exchange_snapshot_v1.py` | Mock/fixture position state |
| `hlm_live_qty_state_v1.py` | State-dependent qty |
| `hlm_live_conditional_prepare_v1.py` | Bybit-shaped `prepare_only` bodies |
| `hlm_live_order_link_v1.py` | Idempotency + `orderLinkId` |
| `hlm_live_order_state_matrix_v1.py` | CONFIGURED/ELIGIBLE/BLOCKED/DEFERRED/PREPARED |
| `hlm_live_order_prepare_v1.py` | Full preview rebuild |
| `hlm_live_hedge_line_drag_sync_v1.py` | Conditional C&R prepare (not MLB amend) |
| `hlm_live_exit_prepare_v1.py` | Mock-fill dynamic exit chain |
| `hlm_live_mock_exchange_v1.py` | Write spy (must stay 0) |
| `tests/test_hlm_live_p2_acceptance_v1.py` | P2 gate extension |
| `tests/test_hlm_live_p3_v1.py` | P3 matrix scenarios |

**Touches:** `hlm_live_transfer_v1.py`, `hlm_live_preview_drag_v1.py`, `hlm_live_service_v1.py`, `hlm_live_drawing_ref_v1.py`, `api.py`, `research_charts.js`, `hlm_hedge_manager_v1.js`, router test.

---

## 4. Conditional Order Parameter Matrix (summary)

| Action | Endpoint family | Side | Idx | Key params |
|--------|-----------------|------|-----|------------|
| `main_long_open` | `POST /v5/order/create` | Buy | 1 | orderType Market/Limit, qty=Q₀ |
| `hedge_open_50` | `POST /v5/order/create` | Sell | 2 | Stop conditional, triggerPrice, triggerDirection, qty=0.5×Q₀ |
| `re_hedge_50` | same | Sell | 2 | qty=max(0,0.5×Q₀−short) |
| `hedge_close_25` | `POST /v5/position/trading-stop` | — | 2 | Partial tp/sl by direction (EXCHANGE_VERIFICATION_PENDING) |
| `hedge_close_rest` | — | — | — | **BLOCKED** KI-003 |
| `combined_tp` | trading-stop / adapter | Sell | 1 | Full long TP |
| `emergency_exit` | — | — | — | **BLOCKED** G-phase in prepare |

All outputs include `prepare_only: true`, `exchange_verification: EXCHANGE_VERIFICATION_PENDING`.

---

## 5. Quantity State Matrix (examples verified in tests)

| Scenario | Q₀ | Long | Short | Action | Qty |
|----------|----|------|-------|--------|-----|
| Initial hedge | 100 | 100 | 0 | hedge_open_50 | 50 |
| Close 25 % | 100 | 100 | 50 | hedge_close_25 | 25 |
| Re-hedge | 100 | 100 | 25 | re_hedge_50 | 25 |
| Re-hedge blocked | 100 | 100 | 50 | re_hedge_50 | 0 (error) |
| Close 25 fail | 100 | 100 | 10 | hedge_close_25 | insufficient |

Re-hedge = **target** 50 %, not +50 %.

---

## 6. Exchange-seitige Orderplanung

- Preview fields: `order_state_matrix`, `start_plan`, `prepared_orders`
- START remains **not armed**; `start_plan.start_armed: false`
- States mostly **DEFERRED/BLOCKED** until live execution phases

---

## 7. Order Ownership

- `hlm_live_order_link_v1.hedge_line_order_link_id(live_setup_id, live_line_ref, generation)`
- Idempotency: `prep:{live_line_ref}:r{revision}:g{generation}`
- Foreign MLB/MSB links rejected in C&R prepare via `order_belongs_to_setup`

---

## 8. Idempotency

- Repeated `live_prepare` without `force_refresh` returns same preview + stable idempotency keys
- Drag bumps `revision` → new idempotency key generation

---

## 9. Preview Drag Frontend

- `handleDrawingEvent`: when `__HLM_LIVE_PREVIEW_ACTIVE`, drag end → `POST /api/research/hlm/live/preview/drag` **without** `drawings/event` (SIM hline price unchanged)
- Overlay → drawing via `drawing_id_from_overlay`
- Panel shows `prepared_orders` state per line

---

## 10. Conditional C&R Preparation

- `hlm_live_hedge_line_drag_sync_v1.prepare_hedge_line_cancel_replace`
- Uses E3 `CrPhase` step list; **not** MLB `amend_limit`
- Stored on preview as `last_drag_cr_plan`

---

## 11. Dynamic Exit Preparation

- `hlm_live_exit_prepare_v1.prepare_dynamic_exits_from_mock_fills`
- Reuses `plan_dynamic_be_exit_sync` + E1/E2 builders
- **F0G** remains blocker on short SL path

---

## 12. Mock Exchange Tests

- `test_hlm_live_p3_v1.py`: 9 tests (entry/hedge/close/re-hedge/C&R/KI-003/idempotency)
- `MockExchangeSpy` — writes must remain 0

---

## 13. START Safety Gate

- Unchanged: `live_start()` → `blocked: true`
- All prepare paths call `assert_live_execution_locked()`
- New route `POST /api/research/hlm/live/prepare/orders` — prepare only

---

## 14. Exchange Write Count

**0** — enforced in gates + tests (`exchange_writes: 0` on preview).

---

## 15. Single/Multi

- Drag uses pane `symbol`; preview per symbol via existing focus symbol
- No cross-symbol preparation in API (symbol required + validated)

---

## 16. Simulator Regression

`pytest research_charts/tests/test_hlm_*.py`: **209 passed**, 2 known dev-only fails → **209/211**.

---

## 17. Golden Accounting Parity

`test_hlm_p5a_combined_be_v1.py`: **11/11** unchanged.

---

## 18. Offene LIVE-Safety-Blocker

| ID | Entscheidung | Code | Test |
|----|--------------|------|------|
| F0F | offen | partial close prepare flags | visible in matrix |
| F0G | offen | exit prepare blocker | P3 exit test hint |
| KI-003 | offen | close_rest blocked | P3 test |
| MASTER_PLAN §50 | offen | partial TP/SL | `EXCHANGE_VERIFICATION_PENDING` |
| START/STOP | offen | `live_start` blocked | P2/P3 tests |

---

## 19. Production Runtime Isolation

- HEAD production still `35e3a1ee`; live worktree uncommitted
- No restarts, no Apache, no new public URL

---

## 20. Minimal LIVE-P4 Plan

1. Wire readonly positions into `exchange_snapshot_for_preview` (non-mock).
2. Worker event ingestion → update snapshot + dynamic exit sync.
3. Execute conditional C&R pipeline (cancel → await → reconcile → create) behind **new** arm flag (not in P4 without user gate).
4. Chart overlay distinction SIM vs LIVE order lines.
5. F0F/F0G/KI-003 user decisions before any arming.

---

**STOP — await user approval for LIVE-P4 and for commit/push.**