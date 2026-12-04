# HLM P1H — REAL Limit Entry Drag / Amend

**Production baseline (pre-P1H deploy):** `ddd30e6e` (`HLM_P1GD_FAILED_ENTRY_RECOVERY_DEDUP_PASS`)  
**Target status:** `HLM_P1H_REAL_LIMIT_ENTRY_DRAG_AMEND_READY_BROWSER_PENDING`  
**Exchange writes by Cursor:** none (read-only checkpoint + code only)

## REAL entry success checkpoint (browser-verified)

| Field | Value |
|--------|--------|
| Audit `real_start_begin` | `2026-12-03T19:37:05Z`, symbol guard **ok** |
| Audit `main_long_open` | `2026-12-03T19:37:15Z` |
| Outbound create payload | `POST /v5/order/create` body in audit `order_params`: linear, DOGEUSDT, Buy, Limit 400 @ **0.05416**, positionIdx 1, GTC |
| `orderLinkId` | `h:bb600d70:6b6742d2` |
| `orderId` (session/terminal) | empty in session JSON at checkpoint; exchange order verified open by operator on Bybit |
| `actual_exchange_writes` | **1** |
| `entry_submit_status` (audit) | `UNKNOWN_RECONCILIATION_REQUIRED` (terminal timeout — no auto cancel/replace) |
| Session snapshot | `real_session_active: true`, `last_entry_actual_exchange_writes: 1`, `preview_revision: 15` |

**Recovery tag / artifact dir:**  
`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1H_REAL_LIMIT_ENTRY_SUCCESS_20261203T193715Z/`  
(copies of live audit tail + `*_real_exec.json` at implementation time)

## P1H implementation summary

1. **Central amend** — `HlmLiveRealExecutor.submit_entry_limit_amend` → `CentralOrderOperations.amend_order` → `POST /v5/order/amend` (price only).
2. **Session** — `execute_main_entry_limit_amend` + `execute_main_entry_price_update` refactored: open entry → amend only; no cancel/replace fallback; inflight `entry_amend_inflight`; fill probe via existing pending reconcile.
3. **API** — `POST /api/research/hlm/live/real/entry/amend` and chart hook `real_entry_amend` via `hlm-exit:…:long_limit_real` drag release.
4. **Chart** — green `LONG LIMIT | {qty} {coin}` overlay (`hlm_live_entry_overlay_v1`), draggable in TRP (`long_limit_real`); local move only, amend on pointer-up.
5. **Tests** — `test_hlm_p1h_entry_amend_v1.py` (+ P1G-D regression): **12 passed**.

## Deploy note

Dashboard **not** restarted in this step. After operator approval: `systemctl --user restart dashboard.service`, then browser verify drag → single amend POST, same `orderId`, panel/overlay sync.

## Browser verification checklist

- [ ] Green long limit line visible with live qty/price
- [ ] Drag does not call network until release
- [ ] Release → exactly one `/v5/order/amend`, price-only body
- [ ] Same `orderId` after success
- [ ] Inflight blocks second drag
- [ ] Immediate-cross dialog when applicable
- [ ] Reject/timeout → line reverts to last confirmed price, no cancel/replace