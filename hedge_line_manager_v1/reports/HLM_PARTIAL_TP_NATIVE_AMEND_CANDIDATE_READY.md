# HLM_PARTIAL_TP_NATIVE_AMEND_CANDIDATE_READY

**Status:** `HLM_PARTIAL_TP_NATIVE_AMEND_CANDIDATE_READY`  
**Baseline:** `stable-hlm-real-hedge-create-amend-partial-tp-create-verified-20261205` (feature tree includes `abf2f238` fast-hedge dispatch)  
**Scope:** Partial TP **create unchanged**; order-id resolve + bind after create; gated native `/v5/order/amend` trigger path; orange REAL overlay; CR still blocked for active partial TP.

## Exchange semantics (documented, not REAL-proven for amend)

| Mechanism | Endpoint | Partial TP amend |
|-----------|----------|------------------|
| Partial TP **create** (unchanged) | `POST /v5/position/trading-stop`, `tpslMode=Partial`, idx 2, Market TP | Verified on REAL cycle (create only) |
| Trading-stop Partial | Docs: **add** partial TP/SL only — **not** used as amend | Intentionally not used for amend |
| Native amend (candidate) | `POST /v5/order/amend` with `orderId` + `triggerPrice` | **Unverified on REAL** — mock/fake-OM tests only |

References: [Amend order](https://bybit-exchange.github.io/docs/v5/order/amend-order), [Trading stop](https://bybit-exchange.github.io/docs/v5/position/trading-stop), [Open orders](https://bybit-exchange.github.io/docs/v5/order/open-order).

**No** cancel/create fallback. **No** automatic replacement order when amend unavailable or rejected.

## Feature gate (production default)

| Env | Default | Effect |
|-----|---------|--------|
| `HLM_PARTIAL_TP_NATIVE_AMEND` | **off** | Orange REAL line shown when TP active + bound; **locked** (no drag amend) |
| `HLM_PARTIAL_TP_NATIVE_AMEND=1` | — | Draggable orange line when `order_map` has confirmed partial TP `order_id`; one amend on drag release |
| `HLM_AUDIT_READ_ONLY=1` / `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` | audit | No live exchange writes from audit/test runs |

Personal REAL verification of partial TP **amend** is **required** before treating amend as production-ready (same bar as hedge native amend rollout).

## Code map

| Area | Module |
|------|--------|
| Gate | `hlm_live_partial_tp_amend_gate_v1.py` |
| Open-order diff / singleton match | `hlm_live_partial_tp_order_resolve_v1.py` |
| Post-create bind (`order_map`, `tp_order_id`) | `hlm_live_partial_tp_bind_v1.py` (+ hook in `hlm_hedge_execution_v1.py` after successful TP create) |
| Preflight + revert price | `hlm_live_partial_tp_amend_preflight_v1.py` |
| Native amend execution | `hlm_live_partial_tp_native_amend_v1.py` → `CentralOrderOperations` / `submit_hedge_conditional_trigger_amend` |
| Session / service / exit drag | `HlmLiveRealSession.execute_partial_tp_line_native_trigger_amend`, `live_real_partial_tp_amend`, `handle_exit_chart_event` (`hedge_close_25_real`) |
| Orange overlay | `hlm_live_partial_tp_overlay_v1.py` (`append_real_partial_tp_overlay`) |
| Chart kind | `KIND_HEDGE_CLOSE_PARTIAL_TP` = `hedge_close_25_real` |

## REAL verification test plan (operator / testnet — not run by Cursor)

1. Preconditions: active long + short hedge; partial TP created via existing worker path; confirm `order_map` / lifecycle `tp_order_id` after bind.
2. Set `HLM_PARTIAL_TP_NATIVE_AMEND=1` on **test** instance only; keep production flag off until pass.
3. Drag orange REAL line once → expect single `POST /v5/order/amend`, **same** `orderId`, unchanged qty in open orders.
4. Confirm trigger via open-order read (not ACK-only): `triggerPrice` matches tick-rounded release price.
5. Reject case: invalid trigger vs last → chart rollback to confirmed exchange price.
6. Ambiguous open-order set (lab only): bind blocked; line locked.

Alternative (doc only, not implemented): standalone conditional Buy Market `reduceOnly` + `closeOnTrigger` for idx 2 — manual qty sync vs position-bound partial TP auto-sizing on flat.

## Automated tests

- New: `tests/test_hlm_partial_tp_native_amend_v1.py` (resolve, ambiguous, bind, gate-off preflight, fake-OM amend confirm, overlay locked without flag).
- Regression (2026-12-05): H1 hedge-lifecycle + panel/COLS/overlay bundle — **111 passed** with `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` (includes new `test_hlm_partial_tp_native_amend_v1.py`, `test_hlm_p1hfg_initial_hedge_partial_tp_v1.py`).

## Preserved constraints

- UI freeze; long limit + REAL hedge amend + fast hedge dispatch unchanged.
- Partial TP create path and qty math unchanged.
- Close Rest / Re-Hedge / Combined BE remain disabled.
- No production restart in this deliverable.

## Missing for production amend

- [ ] REAL (or controlled testnet) proof that Bybit accepts `/v5/order/amend` on the **position partial TP conditional** row returned after `trading-stop` Partial create.
- [ ] Personal sign-off with flag enabled on live stack.