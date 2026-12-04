# HLM P1HF-C — Autonomous live fill audit ready

**Status:** `HLM_P1HFC_AUTONOMOUS_LIVE_FILL_AUDIT_READY`  
**Not granted:** `HLM_P1HFC_LIVE_FILL_VERIFIED` (requires observed personal fill + full T0–T9 analysis)  
**Production:** `a4d3b10f` · MainPID **`2511164`**  
**Recovery:** `HLM_P1HFB_DEPLOYED_AUTONOMOUS_OBSERVE_ONLY_READY`  
**Entry lifecycle freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd` — **preserved**  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` · **no restart** · **no code/config/state edits** by Cursor

---

## 1. Live-audit monitor (prepared)

Reused P1HE-GL pattern with **P1HF-C extended filters** for autonomous fill, WS, and observe-only write detection.

| Item | Value |
|------|--------|
| Runtime dir | `hedge_line_manager_v1/reports/live_audit_runtime_p1hfc/` |
| Status doc | `LIVE_AUDIT_MONITOR_STATUS.md` |
| Log | `monitor_20261204T124636Z.log` (see `current_monitor.log.path`) |
| JSONL tail PID | **2512419** |
| journal filter PID | **2512420** |
| MainPID watched | **2511164** |

**Baseline checkpoint:** `recovery_checkpoints/HLM_P1HFC_AUTONOMOUS_LIVE_FILL_AUDIT_READY_20261204/`

| Baseline | Value |
|----------|--------|
| `real_audit.jsonl` lines | **66** |
| `entry_drag_audit.jsonl` lines | **14** |
| `autonomous_fill_timing` count | **0** |
| Drawings SHA256 | `e266d35b923108edbcd8f3fa4e9a2f7e9afb9a226774c4be4c84afae857873db` |
| REAL sessions | idle (`real_session_active: false`) |
| Symbol guard | `{}` |

---

## 2. Browser independence (pre-fill, read-only)

Evidence collected **without** authenticated `live/real/state` or HLM panel polling:

| Check | Result |
|-------|--------|
| Worker heartbeat advances | `12:45:36Z` → `12:46:08Z` (+32 s) via `user_data/hlm_worker/status.json` only |
| Private WS connected | `ws.connected: true` |
| `execution.fast.linear` subscribed | `true` |
| Single dashboard MainPID | **2511164** on `:3000` |
| Bybit TLS from MainPID | `192.168.40.66 → 18.64.211.95:443` (one private stream path) |
| Competing HLM worker processes | **none** (`pgrep` — no separate `hlm_worker_main`) |
| Duplicate journal/tail monitors | **pruned**; only P1HF-C PIDs remain |
| `order_execution_disabled` | **true** (worker guard) |
| Env observe-only | `HLM_AUTONOMOUS_OBSERVE_ONLY=1`, `HLM_AUTONOMOUS_WORKER_ENABLED=1` |

**Note:** `autonomous_worker.running` in `status.json` can lag; use journal `HLM autonomous worker started` + heartbeat + WS block for liveness.

**REST fallback:** periodic reconcile every **~15 s** when owned sessions exist (`HLM_AUTONOMOUS_RECONCILE_INTERVAL_SEC`); with **no owned session**, fallback is idle — expected pre-fill.

---

## 3. Fill timeline template (post operator fill)

Map audit fields to phases when a personal REAL long fill occurs:

| Phase | Label | Primary evidence | Fields / marks |
|-------|--------|------------------|----------------|
| **T0** | Exchange execution time | WS payload / Bybit `execTime` | `meta.exec_time`, WS message `execTime` |
| **T1** | Private WS receive | in-process WS thread | monotonic `ws_recv` (internal), journal WS activity |
| **T2** | Event queue | `MESSAGE_QUEUE` | `queue_depth` in status merge / timing meta |
| **T3** | Autonomous worker wake | reconcile on wake | `marks_ms.worker_wake`, `meta.ws_hint: true` |
| **T4** | Ownership verification | session scan + fill matcher | quarantine vs match in `analyze_ws_message_for_sessions` |
| **T5** | Position confirmation | REST read in reconcile | `marks_ms.position_confirmation` |
| **T6** | Pending entry promotion | pending reconcile | `promoted: true` in `autonomous_fill_timing` payload |
| **T7** | REAL session activation | session flags | `real_session_active` in `*_real_exec.json` (read-only tail) |
| **T8** | Hedge readiness (diagnostic) | observe-only compute | `hedge_would_run`, `hedge_readiness` in reconcile out → JSONL |
| **T9** | State persistence | audit + session save | `marks_ms.state_persistence`, new JSONL lines |

**Trigger attribution:**

- **WS-first:** `meta.ws_hint: true` + wake before periodic journal line.
- **REST fallback:** `meta.ws_hint` absent/false + `autonomous periodic reconcile` near T3.

---

## 4. Position / identity checklist (fill run)

| Field | Source (read-only) |
|-------|---------------------|
| orderId | `real_audit` / session `order_map` |
| orderLinkId | session + audit |
| execId | WS fast execution / `seen_exec_ids` dedup |
| entry generation | `order_link_id` / session generation |
| exec qty / price | WS + REST snapshot |
| long size | reconcile `confirmed_long_qty` |
| partial limit remainder | open orders REST in pending reconcile |
| REAL session doc | `hlm_live_real_exec_v1/*_real_exec.json` |
| symbol guard | `hlm_active_live_symbols.json` |
| duplicate protection | `_SEEN_EXEC_IDS` + quarantine list in status |

---

## 5. Hedge readiness (diagnostic only)

On fill, expect `autonomous_fill_timing` payload:

- `observe_only: true`
- `actual_exchange_writes: 0` from autonomous path
- `hedge_would_run` / embedded readiness: **50% target**, qty_step, blockers (`entry_only_no_hedge` if entry-only confirm used)

**No hedge orders** — Cursor and autonomous worker remain observe-only.

---

## 6. Observe-only safety (criteria for verified run)

During fill window, autonomous path must show:

| Exchange mutating call | Autonomous allowance |
|------------------------|----------------------|
| create / amend / cancel / TP-SL / hedge / exit | **0** attributed to worker |

Personal actions appear as:

- journal `live/start`, `live/real/line/*`, `drawings/event` with operator client IP
- `execution_timing` / `live_start_timing` with user correlation

Worker JSONL lines must keep `actual_exchange_writes: 0` and `observe_only: true`.

---

## 7. Entry performance (if operator also runs START/amend/cancel)

Compare to frozen GM baselines:

| Phase | Freeze reference | Your fill-session |
|-------|------------------|-------------------|
| START | **~3.73 s** | _TBD_ |
| Amend | **2.08–2.62 s** | _TBD_ |
| Cancel | **~1.54 s** | _TBD_ |

Evidence: `execution_timing`, `live_start_timing`, journal `Langsamer Request`.

---

## 8. Next steps (operator)

1. Monitor is **running** — optional personal REAL long (fill or limit partial).
2. After session: notify for analysis → `HLM_P1HFC_LIVE_FILL_VERIFICATION_REPORT.md` (separate phase).
3. Grant **`HLM_P1HFC_LIVE_FILL_VERIFIED`** only after T0–T9 table is complete.

**Stop monitor (optional):** `kill 2512419 2512420`