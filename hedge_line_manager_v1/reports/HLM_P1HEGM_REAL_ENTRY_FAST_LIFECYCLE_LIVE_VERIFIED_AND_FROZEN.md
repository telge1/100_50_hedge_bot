# HLM P1HE-GM — REAL Entry Fast Lifecycle Live Verified & Frozen

**Status:** `HLM_P1HEGM_REAL_ENTRY_FAST_LIFECYCLE_LIVE_VERIFIED_AND_FROZEN`  
**Recovery tag:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`  
**Prior stable (preserved):** `stable-hlm-real-entry-lifecycle-browser-verified-20261204`  
**Candidate tag (preserved):** `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`  
**Production:** `757911fd` · MainPID `2502313` · P1HE-GL deployed  
**Operator confirmation:** personal browser test after P1HE-GL — **„alles sehr schnell“**  
**Evidence:** P1HE-GL monitor (`monitor_20261204T121626Z.log`), journal, audit JSONL (read-only)  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`

---

## Executive summary

One full **post-GL** REAL cycle (generation **9**) is verified: **1× limit create** (fast-path confirm), **2× amend** (same `order_id`), **1× terminal cancel**, session released to generation **10**. **START HTTP fell from 11.84 s (GJ) to 3.73 s** (`execution_timing`); create confirm **`order_confirmation` ~326 ms** (no 8 s terminal poll); `entry_submit_status` **`EXCHANGE_ACCEPTED`**. Amend/cancel HTTP remain in the **~2.1 s / ~1.54 s** band (GJ-class). Operator UX: fast overlay, draggable, cleanup. **Second full cycle without reset: not observed.** **Prepared entry/drag: not re-exercised** in this post-GL log window (still frozen from earlier phases).

---

## Audit delta (baseline → post-session)

| File | Baseline (post-GL deploy) | After GM session | Δ |
|------|--------------------------:|-----------------:|--:|
| `real_audit.jsonl` | 54 | 66 | **+12** |
| `entry_drag_audit.jsonl` | 12 | 14 | **+2** |
| `entry_drag_frontend_audit` (unknown sym) | 2 | 4 | **+2** (`entry_start_frontend`) |

All post-baseline REAL events are lines **55–66** in `real_audit` (UTC **2026-12-04T12:19:28Z**–**12:20:20Z**).

---

## Personal timeline (local journal ≈ UTC+1 · audit UTC)

| Local (journal) | UTC (audit) | Event | Evidence |
|-----------------|-------------|-------|----------|
| 13:19:27 | 12:19:27Z | START click (`entry_start_frontend`) | `correlation_id` `hlm-start:DOGEUSDT:mx8yasey:h9zrly` |
| 13:19:31 | 12:19:28–31Z | **REAL `live/start`** | HTTP **200**; no slow-request warning |
| 13:19:31 | 12:19:30Z | **Create ACK + open-order confirm** | `main_long_open`; `create_confirmed: true`; status **New** |
| 13:19:36 | 12:19:36Z | Overlay visible (client) | `overlay_visible_ms` **8322** from click |
| 13:19:44 | 12:19:43–44Z | **REAL amend #1** → 0.05487 | same `order_id` |
| 13:19:53 | 12:19:52–53Z | **REAL amend #2** → 0.05462 | same `order_id` |
| 13:20:20 | 12:20:20Z | **REAL cancel** (line delete) | `terminal_confirmed: true`; `released: true` |
| 13:20:12 / 13:20:17 | — | `drawings/event` **200** | **no** matching `entry_limit_amend_*` (UI/chart, not amend writes) |

**Order:** `9510f534-489a-41aa-af8c-1a1ed2962615` · link `h:bb600d70:6be5bdce:g9` · qty **200** · create @ **0.05453**.

---

## Lifecycle reconstruction (post-GL session)

| Phase | Result | Evidence |
|-------|--------|----------|
| **REAL START** | Guard OK (`live_armed: true`); preflight + lock | `real_start_begin` |
| **Exchange create ACK** | REST create **1 write** | `live_start_timing.rest_writes: 1` |
| **Open-order confirmation** | **326 ms** confirm span; via `open_orders` | `live_start_timing` `span_order_confirmation_ms`; `exchange_confirm.via: open_orders` |
| **Order binding** | `order_binding` mark **3714 ms** cumulative | `live_start_timing.marks_ms.order_binding` |
| **Session persistence** | Before HTTP ready | `session_persistence` + `coordination_update` marks |
| **Draggable release** | First amend **~15 s** after `real_start_begin` (operator idle possible); HTTP response **~4.2 s**; overlay visible **~8.3 s** | audit timestamps + `entry_start_frontend`; **`overlay_draggable_ms` not logged** |
| **REAL amend** | **2** successes; amend body uses **`orderId` + `price`** only | `entry_limit_amend_ok` ×2 |
| **REAL cancel** | Terminal **Cancelled**; flat `long_qty: 0` | `line_delete_cancel` + `entry_cancel_terminal_released` |
| **Overlay cleanup** | Backend `released: true`; operator **fast removal** | session terminal + user confirmation |
| **Session / guard release** | `ENTRY_TERMINAL_CANCELLED`, gen **10**, `order_map {}`, guard `{}` | `real_exec.json` read-only |

---

## Performance comparison (measured)

| Operation | P1HE-GH (gen 7) | P1HE-GJ (gen 8) | P1HE-GL personal (gen 9) |
|-----------|----------------:|----------------:|-------------------------:|
| **REAL START HTTP** | **14.16 s** | **11.84 s** | **3.73 s** (`execution_timing.wall_ms` **3729.59**) |
| — frontend HTTP (client) | — | — | **4.18 s** (`http_response_ms` **4182.4**) |
| **Create span** (begin→`main_long_open`) | ~10 s | ~10 s | **~2 s** (12:19:28→12:19:30Z) |
| **REAL amend HTTP** | **8.52 s** | **2.12 / 2.16 s** | **2.62 / 2.08 s** (**2620.62** / **2084.55** ms) |
| **REAL cancel HTTP** | &lt; 5 s | **1.56 s** | **1.54 s** (**1536.65** ms) |
| **Overlay cleanup** | stale | **PASS** | **PASS** (operator + `released: true`) |

### START timing detail (`live_start_timing`, correlation `hlm-start:DOGEUSDT:mx8yasey:h9zrly`)

| Span | ms |
|------|---:|
| `fresh_exchange_preflight` | 403.77 |
| `create_dispatch` | 2311.01 |
| `create_ack` | 320.02 |
| `order_confirmation` | 326.18 |
| `order_binding` | 342.49 |
| **Handler wall** | **3722.18** |

`entry_submit_status`: **`EXCHANGE_ACCEPTED`** (not GJ’s `UNKNOWN_RECONCILIATION_REQUIRED`).

### Amend handler (drag audit `backend_response`)

| # | ms |
|---|--:|
| 1 | 1421.03 |
| 2 | 1363.32 |

### Cancel (`entry_cancel_timing`)

| Phase | ms |
|-------|---:|
| `exchange_ack` | 502.99 |
| `session_persisted` (cum.) | 1528.35 |
| **wall** | **1528.88** |

---

## Exchange writes & integrity

| Op | Requests | `actual_exchange_writes` per event |
|----|---------:|-------------------------------------|
| Create | **1** | 1 |
| Amend | **2** | 1 each |
| Cancel | **1** | 1 |
| **Total REST writes** | **4** | **no duplicates** |

| Check | Result |
|-------|--------|
| Same `order_id` on amends | **9510f534-489a-41aa-af8c-1a1ed2962615** |
| Cancel/Replace ops | **none** (price amend on existing `orderId` only) |
| Terminal cancel | **yes** (`order_history`, `CancelByUser`) |
| HTTP **429** on HLM execution path (13:19–13:20) | **0** (`live/start`, amend `drawings/event`, `line/cancel`, `live/real/state`) |
| HTTP **429** near session (same MainPID) | **1×** `GET …/pane.html` @ 13:18:20 — **not** execution path |
| Slow `live/real/state` (13:19–13:21) | **0** Langsamer warnings; **17** polls **200** |
| Second REAL cycle w/o reset/restart | **not observed** |
| Pools / runtime ports | unchanged (see checkpoint) |
| `drawings.json` SHA | **e266d35b…873db** (unchanged vs GL preflight) |

---

## Not observed in this session (explicit)

- **Second** full REAL START → amend → cancel cycle without reset.
- **Third** amend drag (GJ-style scripts often use 3; this session logged **2** amend writes).
- **`entry_start_frontend` phase `overlay_draggable_ms`** (field absent on captured rows).
- **Prepared entry** / **prepared drag** mutations post-GL (no new prepared-handler rows in drag audit).
- **Fill** / partial fill / position open (limit cancelled unfilled).

---

## Runtime & restart (canonical)

```bash
systemctl --user restart dashboard.service
```

See `DASHBOARD_RESTART.md` and  
`hedge_line_manager_v1/reports/recovery_checkpoints/stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204/CHECKPOINT.md`.

**Freeze policy:** `hedge_line_manager_v1/reports/HLM_ENTRY_LIFECYCLE_FREEZE.md`  
**Hedge prerequisites (not implemented):** `hedge_line_manager_v1/reports/HLM_HEDGE_DEVELOPMENT_PREREQUISITES.md`

---

## Related artifacts

- Deploy: `HLM_P1HEGL_DEPLOYED_LIVE_AUDIT_READY.md`
- GL implementation: `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_REPORT.md`
- Monitor: `live_audit_runtime_p1hegl/monitor_20261204T121626Z.log`