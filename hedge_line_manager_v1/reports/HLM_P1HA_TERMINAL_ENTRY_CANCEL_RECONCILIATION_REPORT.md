# HLM P1H-A — Terminal Entry Cancel Reconciliation

**Status:** `HLM_P1HA_TERMINAL_ENTRY_CANCEL_RECONCILIATION_PASS`  
**Production process:** PID 2409759 still on pre-P1HA bytecode until operator restarts `:3000` (session/guard files already updated on disk).  
**Exchange writes:** none.

## Exchange read-only (reconfirmed)

- Long/Short: 0 / 0  
- Open orders: 0  
- History `h:bb600d70:6b6742d2` → **Cancelled** (`CancelByUser`), orderId `71a51520-dff7-4cc4-8615-69e5b7d10de7`, 400 @ 0.05416, cumExecQty 0  

## Controlled session recovery (approved)

| Action | Result |
|--------|--------|
| Session backup | `.../backups/pre_p1ha_terminal_entry_DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json.20261204T072140Z` |
| orderId in archive | `71a51520-dff7-4cc4-8615-69e5b7d10de7` |
| Limit price | `0.05416` |
| `entry_submit_status` | `ENTRY_TERMINAL_CANCELLED` |
| `real_session_active` | **false** |
| `pending_entry_session_active` | **false** |
| `order_map.live-entry` | **removed** (archived in `terminal_entry_records`) |
| Next `entry_order_link_generation` | **2** |
| Symbol guard | **cleared** (`hlm_active_live_symbols.json` empty) |
| Audit | `entry_terminal_cancel_reconciled` appended (no history deleted) |
| Preview | `real_session_active` false |

## Code changes

- `hlm_live_entry_terminal_reconcile_v1.py` — history-backed terminal classification + lifecycle reconcile  
- Limit `real_session_active` only on **ORDER_CONFIRMED** (not UNKNOWN)  
- Pending ownership for UNKNOWN limit submits  
- `live_real_state` runs lifecycle reconcile when stuck  
- Entry `order_link_generation` for unique new links post-terminal  
- Tests: `test_hlm_p1ha_terminal_entry_cancel_v1.py` (+ P1H / P1G-D regression **17 passed**)

## Operator next steps

1. `systemctl --user restart dashboard.service` when ready (loads P1HA + prior P1H).  
2. Personal START with new limit — new `orderLinkId` generation **2**, preflight gates only.