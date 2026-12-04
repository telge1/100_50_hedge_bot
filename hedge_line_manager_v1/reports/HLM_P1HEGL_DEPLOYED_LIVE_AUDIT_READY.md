# HLM P1HE-GL — Production Deploy & Live Audit Ready

**Status:** `HLM_P1HEGL_DEPLOYED_LIVE_AUDIT_READY`  
**Deploy commit:** `757911fd` (`HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`)  
**Prior production:** `76f65cdf` (MainPID `2495834`, P1HE-GI)  
**Restart (UTC):** `2026-12-04T12:16:30Z` (approx)  
**New MainPID:** `2502313`  
**Stable baseline preserved:** `stable-hlm-real-entry-lifecycle-browser-verified-20261204`  
**Cursor policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`

---

## 1. Preflight (read-only @ 2026-12-04T12:15:55Z)

| Check | Result |
|-------|--------|
| Open orders DOGEUSDT | **0** (`fetch_open_orders`, writes disabled) |
| Positions read | **ok** |
| `entry_submit_status` | `ENTRY_TERMINAL_CANCELLED` |
| `pending_entry_session_active` | **false** |
| `real_session_active` | **false** |
| `order_map` | `{}` |
| `entry_cancel_inflight` / `entry_amend_inflight` | **false** |
| Generation (`entry_order_link_generation`) | **9** (post–gen 8 cancel) |
| Symbol guard `hlm_active_live_symbols.json` | `{}` |
| Unclear inflight | **none** |

**SHA256 preflight backup:**  
`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P1HEGL_DEPLOY_20261204T121555Z/`

| Artifact | SHA256 |
|----------|--------|
| `drawings.json` | `e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db` |
| `…_live_real_exec.json` | `b83f36a1a7cb6d185fdcecb9f7d39f46d439a65247adb54ee04a5bf7aff624d4` |
| `…_live_preview.json` | `f86aae588f33ab8d728879cbe56249a1f88455ab3be0cead05746464f1a50c14` |
| `hlm_active_live_symbols.json` | `44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a` |

**Audit JSONL baseline (pre-deploy):** drag **12**, real **54** (post–P1HE-GJ gen 8 session).

---

## 2. Deployment

```bash
systemctl --user restart dashboard.service
```

Per `DASHBOARD_RESTART.md` (user unit, production **:3000** only).  
Prior P1HE-GI monitor tail/journal stopped before restart.

---

## 3. Post-checks

| Check | Result |
|-------|--------|
| `systemctl --user is-active` | **active** |
| Health `:3000` | **200** |
| `:3001` health | **200** |
| `:3002` health | **200** |
| `:3003` | listener unchanged (`401` unauthenticated health probe — expected) |
| Listener `:3000` PID | **2502313** (= MainPID) |
| Extra `app.py` on :3000 | **none** (2502313 = :3000; 1554351 = :3001) |
| Ports **3001/3002/3003** PIDs | **1554351 / 1629228 / 2320855** (unchanged vs pre-restart) |
| `drawings.json` SHA post-restart | **unchanged** (`e266d35b…`) |
| `live_real_exec.json` SHA post-restart | **unchanged** (`b83f36a1…`) |
| P1HE-GL on disk | `confirm_entry_limit_create`, `_is_gtc_limit_entry_body`, `live_start_timing` — **present** |
| `confirm_entry_limit_create` wired in `_submit_out_from_central_result` | **yes** (limit → create confirm; market → terminal wait unchanged) |
| Amend fast path | `confirm_entry_limit_amend` in `submit_entry_limit_amend` — **unchanged** |
| Cancel terminal path | `cancel_setup_order` **12 s** terminal — **unchanged** |
| Light state code | `_live_real_state_light` in `live_real_state` — **present** (auth required for live API smoke) |
| Cache buster (template) | `hlm_hedge_manager_v1.js?v=hlm-p1hegl-create-fast-path-v1` in `research_charts.html` |

### REAL arming (unchanged)

MainPID environ: `HLM_LIVE_PREVIEW_ENABLED=1`, `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`, `HLM_LIVE_V1_POLICY=1`, `HLM_PRIVATE_READ_ENABLED=1`, `HLM_SIM_ENABLED=1`, `HLM_CANONICAL_POOLS_ROOT=/home/telgenbuescher/projects/orders_hlm_dev`.

**Operator:** hard-refresh browser before first post-GL REAL session (new `hlm-p1hegl-create-fast-path-v1` buster).

---

## 4. Live audit monitor (P1HE-GL)

| Item | Value |
|------|--------|
| Runtime dir | `hedge_line_manager_v1/reports/live_audit_runtime_p1hegl/` |
| Log | see `current_monitor.log.path` |
| JSONL tail PID | **2502518** |
| journal filter PID | **2502519** |
| MainPID watched | **2502313** |

**Watch:** `execution_timing`, `live_start_timing`, `entry_start_frontend`, `live/start`, amend/cancel routes, slow `live/start` warnings.

**Stop:** `kill 2502518 2502519`

---

## 5. Operator comparison template (P1HE-GJ → post-GL)

Fill from monitor + DevTools after your personal session. **GJ reference (gen 8):**

| Phase | P1HE-GJ | Post-GL (your run) | Evidence |
|-------|--------:|--------------------|----------|
| HTTP `live/start` | **11.84 s** | _TBD_ | journal + `execution_timing` / `live_start_timing` |
| `create_ack` → `order_confirmation` | ~8 s poll (old) | _TBD_ (expect **&lt; ~1.25 s**) | `live_start_timing` marks |
| `entry_submit_status` at START | `UNKNOWN` (old confirm) | _TBD_ (`EXCHANGE_ACCEPTED` target) | HTTP response + audit |
| Draggable after START | **~13 s** to 1st amend | _TBD_ | `entry_start_frontend` + drag audit |
| HTTP amend | **2.12 / 2.16 s** | _TBD_ | `execution_timing` |
| Amend handler | **~1.40 / 1.42 s** | _TBD_ | drag audit |
| HTTP cancel | **1.56 s** | _TBD_ | `entry_cancel_timing` |
| Overlay after cancel | removed (GJ) | _TBD_ | chart + purge |
| `live/real/state` light | 0 slow (GJ window) | _TBD_ | journal |
| Second full cycle w/o reset | not logged in GJ | _TBD_ | optional operator |

**Design goal (not SLA):** START HTTP **~2–4 s** under normal RTT with GL create confirm.

---

## 6. Test orphans

No GL E2E harness on production ports. Monitor PIDs only: **2502518**, **2502519**.

---

## Ready

**`HLM_P1HEGL_DEPLOYED_LIVE_AUDIT_READY`** — hard refresh, then personal REAL START → 3× drag → cancel; monitor captures GL timings vs GJ baselines. No Cursor exchange writes.