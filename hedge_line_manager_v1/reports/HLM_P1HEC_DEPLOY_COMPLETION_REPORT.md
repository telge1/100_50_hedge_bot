# HLM P1HE-C — Production Deploy Completion

**Target status:** `HLM_P1HEC_DEPLOYED_BROWSER_PENDING`  
**Deployed commit:** `8517cd50`  
**Recovery tags (unchanged):** `HLM_P1HEC_AUTOMATIC_FLAT_LIFECYCLE_RECONCILIATION_PASS`, `HLM_P1HEC_DOGE_FLAT_SESSION_RECOVERED`  
**Restart:** `systemctl --user restart dashboard.service`  
**No exchange writes** · audit diagnostics used `HLM_AUDIT_READ_ONLY=1` + `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` in separate Python processes only.

---

## Pre-restart (read-only audit)

| Check | Result |
|-------|--------|
| Git tree | `8517cd50` |
| MainPID | `2434931` |
| Long / Short | 0 / 0 |
| Open orders | **0** |
| `real_session_active` | **false** |
| `pending_entry_session_active` | **false** |
| `entry_submit_status` | `ENTRY_POSITION_FLAT_RECONCILED` |
| `entry_order_link_generation` | **4** |
| `order_map` | empty |
| Symbol guard | **{}** (free) |
| `HLM_LIVE_REAL_WRITES` / `USER_REAL_ARMED` | `1` / `1` |
| `HLM_DEV_MODE` | unset |
| Pools roots | unchanged |

---

## Restart

Canonical: `systemctl --user restart dashboard.service`

---

## Post-restart

| Check | Result |
|-------|--------|
| Service | **active** |
| MainPID | **2438792** |
| `:3000` listener | PID **2438792** only |
| `/api/health` | **200** |
| Port **3002** | PID **1629228** (unchanged) |
| Port **3003** | PID **2320855** (unchanged) |
| REAL arming env | `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1` |
| `HLM_DEV_MODE` | unset |
| `POOLS_OB_DELTA_BOT_ROOT` / `HLM_CANONICAL_POOLS_ROOT` | unchanged |
| Exchange long/short / orders | 0 / 0 / **0** |
| Session / guard / gen | flat reconciled / free / **4** |
| P1HE-C loaded | `live_real_state` → `flat_position_reconcile`; worker → `maybe_flat_reconcile_at_worker_tick` |

**Worker / browser:** Flat lifecycle runs inside `live_real_state` (and worker tick invoked from that path). There is no separate background daemon; any client that POSTs `/api/research/hlm/live/real/state` with default `worker_tick` triggers the same reconciliation (not panel-exclusive).

---

## Operator (browser pending)

1. Hard refresh chart assets.
2. Confirm REAL inactive, guard free, pools OK, drawings + entry config intact.
3. New REAL START when ready (generation **4** link id after validation).

---

## Tags

- Deploy: `HLM_P1HEC_DEPLOYED_BROWSER_PENDING`