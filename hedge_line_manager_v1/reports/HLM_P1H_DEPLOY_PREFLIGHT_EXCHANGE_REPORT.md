# P1H Deploy — Read-only Exchange & Session Reconciliation

**Timestamp (UTC):** 2026-12-04 (pre-restart probe)  
**Symbol:** DOGEUSDT  
**Entry link:** `h:bb600d70:6b6742d2`  
**No exchange writes by Cursor.**

## 1. Exchange snapshot (private read, canonical `BybitOrderManager`)

| Check | Result |
|--------|--------|
| Long size (positionIdx 1) | **0** |
| Short size (positionIdx 2) | **0** |
| Open limit/stop orders (`Order` + `StopOrder`) | **0** |
| Conditional on book | none |

## 2. Order history — entry link resolved (`GET /v5/order/history`)

| Field | Value |
|--------|--------|
| **orderId** | `71a51520-dff7-4cc4-8615-69e5b7d10de7` |
| **orderLinkId** | `h:bb600d70:6b6742d2` |
| **Limit price** | **0.05416** |
| **qty** | 400 |
| **orderStatus** | **Cancelled** |
| **cancelType** | **CancelByUser** |
| **cumExecQty** | 0 |
| **leavesQty** | 0 |
| **rejectReason** | `EC_PerCancelRequest` |

**Interpretation:** `UNKNOWN_RECONCILIATION_REQUIRED` at 19:37:15Z is explained — create **write=1** succeeded, but terminal polling timed out while the order was no longer on the open book; history shows user cancel shortly after create (~34s), zero fill.

## 3. Local session vs exchange

| Session field | On-disk value | Exchange truth |
|---------------|---------------|----------------|
| `order_map.live-entry.order_id` | *(empty)* | should be `71a51520-dff7-4cc4-8615-69e5b7d10de7` (history) |
| `order_map.live-entry.order_link_id` | `h:bb600d70:6b6742d2` | matches |
| `entry_submit_status` | `DEFINITIVELY_REJECTED` | consistent with **cancelled**, not open |
| `pending_entry_session_active` | false | correct (not pending open limit) |
| `real_session_active` | true | no long on exchange — hedge session without position |
| `last_entry_actual_exchange_writes` | 1 | matches audit |

## 4. P1H draggable overlay (post-704d688e logic)

With **no open entry** on exchange, `build_real_limit_entry_overlay` returns **None** — no green drag line until a **new** REAL limit is accepted and remains open. This is expected; amend/drag code is deployed but browser drag test requires a fresh open limit.

## 5. Deploy decision

Exchange state is **eindeutig** (flat, entry **cancelled**, not ambiguous). **Production restart approved** for P1H code load. Browser drag amend on the 19:37 order is **not** possible — order no longer open.