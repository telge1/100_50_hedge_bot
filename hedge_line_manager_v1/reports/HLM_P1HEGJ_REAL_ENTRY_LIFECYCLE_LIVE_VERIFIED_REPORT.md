# HLM P1HE-GJ — REAL Entry Lifecycle Live Verified

**Status:** `HLM_P1HEGJ_REAL_ENTRY_LIFECYCLE_LIVE_VERIFIED`  
**Recovery tag:** `stable-hlm-real-entry-lifecycle-browser-verified-20261204`  
**Production:** `76f65cdf` · MainPID `2495834`  
**Operator confirmation:** personal browser test after P1HE-GI — **„alles sehr schnell“**  
**Evidence:** P1HE-GI monitor log, journal, audit JSONL (read-only)  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`

---

## Executive summary

One full **post-GI** REAL cycle (generation **8**) is verified in production logs: **1 create**, **2 amends** (same `order_id`), **1 terminal cancel**, session released to generation **9**. Compared to **P1HE-GH**, amend and cancel HTTP latency dropped sharply; **`live/real/state`** no longer produced **5–12 s** slow-request warnings during the active window; **first draggable amend ~13 s** after create vs **~84 s** in GH. **START HTTP** improved (**11.84 s** vs **14.16 s**) but remains dominated by exchange path (~10 s begin→open unchanged). **Overlay cleanup:** session/backend released; operator reports immediate UX (GI client purge). **One HTTP 429** on pane bootstrap, **none** on `live/real/state` during REAL.

---

## Personal timeline (CET / journal + audit UTC)

| Local (CET) | UTC (audit) | Event | Evidence |
|-------------|-------------|-------|----------|
| ~13:00:31 | — | SIM `entry/cancel` (prep) | journal |
| ~13:00:53 | — | SIM `entry/prepare` | journal |
| ~13:01:34 | 12:01:24–34Z | **REAL `live/start`** | slow **11.84 s**; `real_start_begin` → `main_long_open` **10 s** |
| ~13:01:47 | 12:01:46–47Z | **REAL amend #1** → 0.05434 | `drawings/event`; `execution_timing` **2123.86 ms** wall |
| ~13:02:10 | 12:02:10Z | **REAL amend #2** → 0.05477 | `execution_timing` **2164.57 ms** wall |
| ~13:02:24 | 12:02:24Z | **REAL cancel** | `line/cancel`; `execution_timing` **1564.11 ms** wall |
| ~13:02:41 | — | SIM `entry/cancel` (post-REAL cleanup) | journal |

**Order:** `7198b2a4-fdc8-4ff4-833d-1990df625727` · link `h:bb600d70:0eac0af7:g8` · qty **200** · create @ **0.05459**.

---

## Performance comparison GH vs GI

| Operation | P1HE-GH (gen 7, measured) | P1HE-GJ (gen 8, measured) | Delta |
|-----------|---------------------------|-----------------------------|--------|
| **REAL START HTTP** | **14.16 s** | **11.84 s** (`execution_timing` **11800.98 ms**) | **−2.32 s** (~16%) |
| **Create span** (audit begin→open) | **~10 s** | **~10 s** (12:01:24→12:01:34Z) | unchanged |
| **Entry draggable** (open→1st amend) | **~84 s** | **~13 s** (12:01:34→12:01:47Z) | **~71 s faster** |
| **REAL amend HTTP** | **8.52 s** | **2.12 s** / **2.16 s** (avg **~2.14 s**) | **~−6.4 s** (~75%) |
| **Amend handler** (drag audit wall) | **~1.80 s** | **~1.40 s** / **~1.42 s** | slightly faster |
| **REAL cancel HTTP** | **&lt; 5 s** (no fine wall) | **1.56 s** (`entry_cancel_timing` **1556.42 ms**) | faster, fully logged |
| **Overlay after cancel** | stale client line (GH) | operator: **removed / fast**; `released: true` | **fixed (GI purge + UX)** |
| **Session release** | confirmed g8 | confirmed **g9**, `ENTRY_TERMINAL_CANCELLED` | OK |
| **Full-state reconcile** (`live/real/state` slow warnings) | **5–12 s** (many) | **0** slow warnings in 13:01:30–13:02:30 window (**15** polls) | **GI light poll effective** |

---

## Exchange writes (personal session only)

| Op | Count | `actual_exchange_writes` |
|----|------:|--------------------------|
| Create | **1** | audit `main_long_open` |
| Amend | **2** | both `entry_limit_amend_ok` on **same** `order_id` |
| Cancel | **1** | `line_delete_cancel` |
| **Total** | **4** | no duplicate writes beyond one per mutation |

`entry_submit_status` at create remains **`UNKNOWN_RECONCILIATION_REQUIRED`** in audit (fail-closed ACK path unchanged); despite that, **draggable amend at ~13 s** vs GH **~84 s** shows GI binding + light poll + reduced contention helped UX without extra writes.

---

## Timing detail (GI, audit-backed)

### START — `execution_timing` / `live_start`

- `http_request_timing.wall_ms`: **11800.98**
- `serialized_setup_lock_wait_ms`: **0**
- Journal: **11.84 s** wall

### Amend #1 — `execution_timing` `real_entry_amend_drag`

- HTTP `wall_ms`: **2123.86**
- Lock acquired mark: **720.38 ms** (remainder = handler + exchange)
- Drag audit handler `backend_response`: **1402.49 ms**

### Amend #2

- HTTP `wall_ms`: **2164.57**
- Drag audit handler `backend_response`: **1424.08 ms**

### Cancel — `execution_timing` + `entry_cancel_timing` on `line_delete_cancel`

| Phase | ms |
|-------|-----|
| `cancel_request` → `exchange_ack` | **530.07** |
| `session_persisted` (cumulative) | **1555.89** |
| `entry_cancel_timing.wall_ms` | **1556.42** |
| HTTP `wall_ms` (`live/real/line/cancel`) | **1564.11** |

`terminal_confirmed: true` · `released: true` · `rest_writes: 1`

---

## Confirmations checklist

| Check | Result |
|-------|--------|
| Create / amend / cancel request counts | **1 / 2 / 1** |
| Same `order_id` on amends | **7198b2a4-…** (both amends) |
| Duplicate exchange writes | **none** |
| Cancel terminal | **yes** (`order_history`) |
| REAL overlay backend after cancel | session released; **0** open orders |
| Session + guard | `ENTRY_TERMINAL_CANCELLED`, gen **9**, `order_map {}`, guard `{}` |
| Next START without prod reset | **ready** (terminal archive g8; no pending) — *second REAL start not executed in this log window* |
| Pools | no deploy SHA change to pool modules; ports unchanged |
| Drawings | SHA **unchanged** `e266d35b…` (vs deploy preflight) |
| Test orphans | monitor PIDs **2496010/2496011** only; no E2E harness on 3203 |
| HTTP **429** | **1×** `POST /api/research/pane` @ 13:00:15 (page load); **0×** on `live/real/state` during REAL |

---

## Runtime & restart (canonical)

Documented in checkpoint:  
`hedge_line_manager_v1/reports/recovery_checkpoints/stable-hlm-real-entry-lifecycle-browser-verified-20261204/CHECKPOINT.md`

```bash
systemctl --user restart dashboard.service
```

Per `DASHBOARD_RESTART.md` — user unit, verify `:3000` health **200**, MainPID = listener.

---

## Monitor artifacts

- Log: `hedge_line_manager_v1/reports/live_audit_runtime_p1hegi/monitor_20261204T115900Z.log`
- Baseline → post-session: real_audit **42 → 54** lines; drag **10 → 12**; new **`execution_timing`** rows **44–45, 47–48, 53–54**

---

## Residual notes (evidence-bound)

- **START HTTP ~11.8 s** still above 1–2 s design goal — exchange create + confirm path still ~10 s; GI saved mainly UI contention and post-start bind latency, not exchange RTT.
- **UNKNOWN** at ACK on create persists; execution guards unchanged (by design).
- Operator subjective speed aligns with **amend/cancel/state-poll** metrics; START remains the longest single HTTP.

---

**Target achieved:** `HLM_P1HEGJ_REAL_ENTRY_LIFECYCLE_LIVE_VERIFIED`