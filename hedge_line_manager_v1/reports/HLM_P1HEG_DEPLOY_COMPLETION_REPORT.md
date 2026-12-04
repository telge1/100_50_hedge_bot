# HLM P1HE-G — Production Deploy Completion

**Target status:** `HLM_P1HEG_DEPLOYED_BROWSER_PENDING`  
**Deployed commit:** `2a7f6bcb`  
**Recovery tag:** `HLM_P1HEG_REAL_ENTRY_AMEND_FAST_PATH_PASS`  
**Restart:** `systemctl --user restart dashboard.service` (per `DASHBOARD_RESTART.md`)  
**No exchange writes** · audits: `HLM_AUDIT_READ_ONLY=1` + `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` in separate Python processes only.

---

## Pre-restart (read-only audit)

| Check | Result |
|-------|--------|
| Git tree (disk) | `2a7f6bcb` |
| Prior MainPID | `2445505` (code pre-P1HE-G until restart) |
| `/api/health` | **200** |
| Port **3001** / **3002** / **3003** | `1554351` / `1629228` / `2320855` |
| Exchange long / short | **0** / **0** |
| Open entry order | **1** · `ca92d3bf…` · `h:bb600d70:b559e354:g4` · **New** · qty **200** |
| `pending_entry_session_active` | **true** |
| `real_session_active` | **false** |
| `entry_submit_status` | `EXCHANGE_ACCEPTED` |
| `entry_amend_inflight` | **false** |
| `entry_submit_inflight` | unset |
| `order_map` `live-entry` | bound to same orderId / linkId |
| `entry_order_link_generation` | **4** |
| Active LIVE symbol | DOGEUSDT → `hlm-dogeusdt-baee881d` armed |
| `drawings.json` | **22** · orphan IDs **0** |
| Session / drawings SHA | `23ac1261…` / `e266d35b…` |
| REAL arming | `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1` |
| `HLM_DEV_MODE` / mock | unset |
| Pool roots | unchanged |

**Deploy gate:** pending entry with live resting limit — ownership and link generation **g4** explicit; no amend/submit inflight → **proceed**.

---

## Restart

```bash
systemctl --user restart dashboard.service
```

---

## Post-restart

| Check | Result |
|-------|--------|
| Service | **active** |
| MainPID | **2452891** |
| `:3000` listener | PID **2452891** only |
| `/api/health` | **200** |
| Port **3001** | PID **1554351** (unchanged) |
| Port **3002** | PID **1629228** (unchanged) |
| Port **3003** | PID **2320855** (unchanged) |
| P1HE-G on disk / runtime tree | `confirm_entry_limit_amend` in amend path; `pending_entry_pre_amend_reconcile` present |
| Session / drawings SHA | **unchanged** vs pre-restart |
| Exchange open orders | **1** · same `ca92d3bf…` / **g4** / **New** |
| `entry_amend_inflight` | **false** |
| `drawings.json` | **22** · **0** orphans |
| P1HE-E isolation tests | **11 passed** (`test_hlm_p1hee_production_state_isolation_v1.py`) |
| REAL arming / pool ENV | unchanged |

---

## Operator (browser pending)

1. Hard refresh chart / HLM JS (`research_charts.js`, `hlm_hedge_manager_v1.js`).
2. REAL pending entry line **g4** still draggable; amend should use fast path (no 4s/8s polls).
3. Pools + 22 drawings spot-check.
4. **No** test amends on production unless operator-initiated.

---

## Tags

- Recovery: `HLM_P1HEG_REAL_ENTRY_AMEND_FAST_PATH_PASS`
- Deploy: `HLM_P1HEG_DEPLOYED_BROWSER_PENDING`