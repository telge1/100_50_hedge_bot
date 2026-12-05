# HLM_PARTIAL_TP_NATIVE_AMEND_EXCHANGE_VERIFIED_ACTIVATION_READY

**Date:** 2026-12-05 (UTC+3)  
**Lab REAL proof:** Order Execution Lab **U-M-A** (`UMA`), mainnet — archived in `bybit_order_execution_lab`  
**HLM candidate:** `54ec04ad` (ancestor of HEAD `6778b295`) — **no new amend implementation**

## 1. REAL evidence (Lab U-M-A)

| Field | Value |
|-------|--------|
| Symbol | DOGEUSDT |
| Order-ID | `a0cfc5d0-58b3-45ec-ba3c-c8621a03c95a` |
| Trigger | `0.04252` → `0.04300`, qty **75** unchanged |
| Endpoint | `POST /v5/order/amend` |
| retCode / retMsg | **0** / **OK** |
| `verification_pass` | **true** (not ACK-only) |
| Writes | **1** — no cancel/create |

**Archive:** `bybit_order_execution_lab/docs/real_verification/DOGEUSDT_UMA_MAINNET_20261205T1151Z.json`  
**Matrix:** U-M-A → **EXCHANGE_PLACEMENT_VERIFIED** (`REAL_ORDER_VERIFICATION_MATRIX.md`)

## 2. HLM ↔ Lab payload parity (four fields)

Both paths call `CentralOrderOperations.amend_order(..., trigger_price=…)` → `amend_order_body` → `_post("/v5/order/amend")`.

| Key | Lab `UMA` | HLM `submit_hedge_conditional_trigger_amend` |
|-----|-----------|-----------------------------------------------|
| `category` | `linear` | `linear` |
| `symbol` | upper symbol | upper symbol |
| `orderId` | session partial TP id | mapped `order_id` |
| `triggerPrice` | new trigger only | new trigger only — **no `price` / `qty`** |

HLM executor excerpt: `hlm_live_real_execution_v1.py` — `ops.amend_order(symbol=…, order_id=…, trigger_price=str(trigger_price))` only.

Lab and HLM share `order_engine.payload_builders.amend_order_body` (same repo engine root).

**MOCK proof:** `test_hlm_partial_tp_native_amend_v1.py::test_native_partial_tp_amend_confirms` — one amend call, `triggerPrice` updated, same `orderId`, qty unchanged on fake OM.

## 3. HLM candidate checklist (`54ec04ad` path)

| Requirement | Implementation |
|-------------|----------------|
| Partial TP **order_id** binding | `hlm_live_partial_tp_bind_v1.py` → `order_map[live_line_ref]` + `hedge_lifecycle_p1hfg.tp_order_id`; `chart_kind` **`hedge_close_25_real`** |
| Overlay | `hlm_live_partial_tp_overlay_v1.py` — orange **REAL PARTIAL TP** line; draggable only when `HLM_PARTIAL_TP_NATIVE_AMEND=1` and bound `order_id` |
| Native amend | `execute_partial_tp_native_trigger_amend` → `submit_hedge_conditional_trigger_amend` |
| Exchange confirmation | `confirm_hedge_conditional_trigger_amend` — open-order `triggerPrice` match (not ACK-only); timeout → `needs_reconcile`, **no auto-retry loop** |
| Same qty / order id | Amend body excludes qty; session `order_map` retains `order_id` |
| Reject / confirm fail | `chart_rollback: true`, `revert_price`, `no_cr_fallback: true` in `execute_partial_tp_native_trigger_amend`; exit drag handler applies rollback |
| UNKNOWN / bad TP state | `partial_tp_amend_preflight` blocks `TP_UNKNOWN`, `TP_FILLED`, `TP_REJECTED` |

**Regression (this session):**  
`test_hlm_partial_tp_native_amend_v1.py` + `test_hlm_verified_hedge_create_path_restored_v1.py` — **13 passed** with `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`.

## 4. Production activation — **NOT APPLIED**

| Guard | Current state (read-only probe) |
|-------|----------------------------------|
| `HLM_PARTIAL_TP_NATIVE_AMEND` on `:3000` | **unset** |
| Dashboard restart | **none** (this task) |
| Exchange | Short **150** DOGE idx2; open orders **2** (incl. verified partial TP @ `0.043` / 75 DOGE + separate order) |

**Operator constraints (until explicit flat + deploy approval):**

- No restart while lab/manual position or orders remain.
- HLM must **not** adopt the lab-created order (`order_map` is session-scoped; lab order is not HLM-bound).
- No automatic close / no Cursor exchange writes.

### Activation runbook (when flat)

1. Confirm **flat**: 0 positions, 0 open orders for symbol (personal exchange check).
2. Personal deploy approval for dashboard restart.
3. Set **`HLM_PARTIAL_TP_NATIVE_AMEND=1`** on dashboard process env (systemd drop-in or equivalent).
4. Restart **`:3000` only** per deploy ticket; smoke: gate OFF without REAL session, gate ON in REAL with bound TP.
5. First live partial TP amend only inside owned HLM REAL session with bound `order_id`.

## 5. Explicit non-goals (unchanged)

No performance work, no new order engine, no cancel/create fallback, hedge-create / native hedge amend / partial TP **create** unchanged, pools/indicators unchanged. Close Rest / Re-Hedge / Combined BE remain disabled per product policy.

---

**Status:** superseded by `HLM_PARTIAL_TP_NATIVE_AMEND_ACTIVATED_READY` (2026-12-05).  
**Flag on production:** **`HLM_PARTIAL_TP_NATIVE_AMEND=1`** after flat preflight deploy `2802036`.