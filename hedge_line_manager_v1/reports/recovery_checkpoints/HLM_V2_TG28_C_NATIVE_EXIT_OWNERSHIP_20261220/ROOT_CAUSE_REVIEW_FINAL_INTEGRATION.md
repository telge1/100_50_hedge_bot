# TG28-C — Final root cause review (READ_ONLY)

**Candidate:** `d3407c25` · **Mode:** CONTROLLED / verification-only (no app or production changes in this checkpoint)

## 1. Early WS execution before native `order_id` bind

### Observed behavior (code)

- Worker engine classifies each execution WS via `load_real_session` + `classify_event_ownership`. Unknown `orderId` → **`quarantine`** (`unknown_order_id`); no durable quarantine replay loop exists (`hlm_worker_engine_v1.py`).
- **Production recovery (existing):** `hlm_live_real_worker_bridge_v1.py` calls **`recover_owned_order_executions`** for each **owned** order WS result (Filled / cumulative exec) on the worker tick — REST `GET /v5/execution/list`, then canonical merge + ledger apply (`hlm_worker_execution_accounting_recovery_v1.py`).
- Entry-specific: `try_recover_live_entry_executions_after_rest_confirm` (same recovery primitive, `order_map` live-entry only).

### Root cause (test vs production gap)

- Integration test **`test_ws_order_before_rest_confirmation_then_no_lost_executions`** re-ingests the same execution message after bind. That proves **dedupe + ownership** after session persist; it does **not** invoke the worker bridge.
- **Automatic production path** for the same gap is **not** quarantine drain; it is **`recover_owned_order_executions` after native exit bind + Filled (or deficit) order observation** (covered by **`test_early_close_exec_rest_recovery_after_native_bind`**).

### Smallest correction plan (application — not implemented here)

- Extend **`accounting_deficits_for_session`** / flat **`try_recover_session_accounting_deficits`** to include **bound `exit_legs` order ids** (see §3) so flat release also backfills missed native closes when order WS was incomplete.
- Optional: invoke existing **`recover_owned_order_executions`** once when **`native_exit_bind`** persists on session (worker bridge already does this for owned **order** rows on the same tick when lifecycle is Filled).

---

## 2. Native TP/SL — HLM vs foreign identical-price orders

### Existing deterministic correlation (TG28-C)

| Mechanism | Source | Role |
|-----------|--------|------|
| **`native_exit_bind_pending`** | `build_exit_leg_record` after successful HLM **trading-stop** write + REST price confirm | Admission gate: bind only while HLM awaits first WS `orderId` |
| **`exchange_confirmed_price`** | REST trading-stop reconcile on HLM dispatch | Trigger tick must match confirmed price (not price-only bind) |
| Shape filter | `resolve_native_exit_leg_from_observation` | Empty `orderLinkId`, positionIdx + stopOrderType + side + reduce-only |
| Session scope | trade_generation, `live_setup_id`, position_idx | Stale / foreign setup rejection |
| **`createType`** | WS raw row | `CreateByTakeProfit` / `CreateByStopLoss` filter |

### Root cause (residual ambiguity)

- **`native_exit_bind_pending` + matching trigger** does **not** prove exchange order was created by HLM if a **manual native TP/SL** is placed at the **same trigger** during the pending window (`test_identical_price_foreign_with_pending_same_trigger_adoption_risk`).

### Smallest correction plan

- **Operational:** do not place manual position TP/SL on the same symbol/idx while `native_exit_bind_pending` is true (existing gate is intentionally session-scoped, not exchange-attested).
- **Code (smallest, reuse):** persist and require correlation already present on exit dispatch path (`hlm_live_real_exit_sync_v1` **`action_id`** / gate metadata in `central_ops`) on the exit leg row before bind — **no new sync layer**, only tighten bind admission using existing dispatch evidence (operator approval required).

---

## 3. `accounting_deficits_for_session` and `order_map` only

### Root cause

- `accounting_deficits_for_session` iterates **`session["order_map"]` only** (`hlm_flat_accounting_recovery_v1.py` L147–172).
- Partial TP (TG20) recovery works because **`hedge_close_25`** is an **`order_map`** row with `order_id` + `order_link_id`; flat reconcile calls **`try_recover_session_accounting_deficits`** → **`recover_owned_order_executions`** per deficit.
- Native full exits live on **`exit_legs`** with bound `order_id` after TG28-C; they are **owned** via `find_session_order_id_bindings` for WS classification but **never scanned** for ledger deficits at flat release.

### Consequence (TG28 production class)

- Exchange flat + missing closing fills in worker ledger may reach **`FLAT_EXCHANGE_FLAT_ACCOUNTING_RECOVERY_PENDING`** or block convergence even when native ids are bound, unless recovery ran on the **order** WS tick.

### Smallest correction plan

- In **`accounting_deficits_for_session`**, for each `exit_legs` leg with `order_id` and terminal observation, call existing **`accounting_deficit_for_owned_order`** (same as `order_map` loop). **`try_recover_session_accounting_deficits`** then reuses **`recover_owned_order_executions`** without new writers.

---

## 4. Remaining-order cleanup before flat release

### What actually runs

| Step | Component | Scope |
|------|-----------|--------|
| `open_orders_remain` | `assess_flat_release_eligibility` | REST snapshot `open_orders_total` / entry matches |
| Cancel | `_cancel_owned_setup_orders_before_flat_release` → **`cancel_all_setup_orders_real`** | **Only orders with `h:` `orderLinkId` belonging to setup** (`hlm_live_real_emergency_v1.py`) |
| Session-owned block | `assess_owned_orders_flat_block` | **`order_map` + hedge_lifecycle `order_id`**, via order authority observations — **not `exit_legs`** |
| Native TP/SL | Position-attached, empty `orderLinkId` | **Not cancelled** by `cancel_all_setup_orders_real`; typically **filled or cancelled by exchange** when position closes |

### Verification (tests, no terminal status preset)

- Post-close TG28 harness: **`open_orders_total=0`** flat snapshot releases session without presetting `order_map` exchange_status (`test_full_tg28_closure_worker_lifecycle`).
- Linked-order cleanup: **`test_flat_release_invokes_cancel_port_when_linked_open_orders_remain`** — cancel port invoked when flat book + open linked orders remain (no manual Filled preset).

### Root cause (fixture vs production)

- Earlier integration shortcut (preset `order_map` to Filled) masked **`owned_non_terminal_orders`** when exchange snapshot incorrectly showed **open orders while book flat**. Real TG28 closure: native stops **fill**, snapshot **`open_orders_total=0`**.
- If disarmed production calls cancel port, **`real_execution_locked`** prevents cancel (`owned_order_cancel` blocked) — flat release stays on **`open_orders_remain`** until operator arms or orders clear.

### Smallest correction plan

- Document: flat release depends on **accurate REST open-order snapshot**; native exits rely on **fill/position close**, not linked cancel.
- No new cancel layer for empty-link natives unless operator approves extending **`cancel_all_setup_orders_real`** to include **session-bound `exit_legs.order_id`** (reuse ownership bindings, explicit scope).

---

## Regression evidence

```bash
PYTHONPATH=src:dashboard:. python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_tg28_c_final_integration_v1.py \
  dashboard/research_charts/tests/test_hlm_tg28_c_native_exit_ownership_v1.py -q
```

**No production deployment** in this checkpoint.