# HLM P1HF-E — Deployed priority fill live audit ready

**Status:** `HLM_P1HFE_DEPLOYED_PRIORITY_FILL_LIVE_AUDIT_READY`  
**Deploy commit:** `b1b99fd1`  
**Impl tag:** `HLM_P1HFE_PRIORITY_FILL_PROCESSING_PASS`  
**Entry freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd` — **preserved**  
**WS-first live tag:** `stable-hlm-autonomous-ws-first-live-fill-verified-20261204` — **preserved**  
**Live fill performance:** **LIVE_PENDING** (await next personal fill post-deploy)

---

## 1. Safety preflight (priority fast path)

| Requirement | Verification |
|-------------|----------------|
| `long_qty > 0` alone ≠ promotion trigger | Fast terminal skip only when **`priority_ws_fill`** (requires WS `exec_id` wake after `match_execution_to_owned_session`) **and** REST position probe |
| Execution ↔ HLM order binding | WS gate: setup link, **generation**, `order_id` / `order_link_id`, `MAIN_LONG_OPEN` tag, `classify_event_ownership` — stale/foreign → **quarantine**, no wake |
| Partial fills | WS **accumulator** `cum_exec_qty_session`; if position still 0, priority path uses **0.6 s** terminal poll (not skip) |
| Foreign long positions | Unmatched WS → no priority wake; periodic path still uses **order terminal** when `long_qty == 0` |
| Stale snapshots | Session doc reloaded under **`serialized_setup`**; generation checked on WS match |
| Premature guard/session release | Promotion only via existing `entry_allows_live_session` + pending→REAL rules; no change to flat/guard release semantics |
| Lost executions | `_SEEN_EXEC_IDS` dedup; unmatched logged in `ws_execution_telemetry`; periodic REST fallback remains |
| Observe-only fail-closed | `HLM_AUTONOMOUS_OBSERVE_ONLY=1` · journal `observe_only=True` · `execution_armed=false` in status |
| No autonomous exchange writes | Preflight session idle; regression + prior live audit **0** autonomous writes |

**Regression:** **52/52** pass (isolated fake exchange, network guard on).

---

## 2. Pre-restart read-only exchange & state

| Check | Value |
|-------|--------|
| DOGEUSDT open orders | **0** |
| Long / short position | **0** / **0** |
| `real_session_active` | **false** |
| `pending_entry_session_active` | **false** |
| `entry_order_link_generation` | **16** |
| `order_map` | **{}** |
| Cancel / amend inflight | **false** / **false** |
| Symbol guard (`hlm_active_live_symbols.json`) | **`{}`** · SHA `44136fa3…aff8a` |
| Drawings SHA256 | `e266d35b…873db` (**unchanged** post-restart) |
| MainPID (before) | **2521671** @ `cf5374fb` |

Backup: `recovery_checkpoints/HLM_P1HFE_DEPLOY_PREFLIGHT_20261204/`

---

## 3. Deploy

```bash
systemctl --user restart dashboard.service
```

| Item | After |
|------|--------|
| MainPID | **2529005** |
| `/api/health` | **200** |
| `:3000` listener | PID **2529005** only |
| On-disk commit | **`b1b99fd1`** |
| Drawings SHA | **unchanged** |
| Ports 3001/3002/3003 | PIDs **1554351** / **1629228** / **2320855** (unchanged) |

---

## 4. Post-deploy verification

| Item | Result |
|------|--------|
| Autonomous worker | **running** · `observe_only=true` |
| Private WS | **connected** · `execution.fast.linear: true` |
| Priority wake path | Code: `exec_id` → `appendleft` + `priority_ws_fill` + `blocking` lock |
| REST fallback | Periodic reconcile thread active |
| Timing instrumentation | `wall_utc`, `queue_wait_ms`, `audit_ts_marks_end_of_reconcile` in worker |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** |
| Autonomous hedge/exit execution | **disabled** (`execution_armed=false`) |
| Personal REAL arming | Unchanged (`HLM_LIVE_USER_REAL_ARMED=1`, `HLM_LIVE_REAL_WRITES=1`) |
| `HLM_DEV_MODE` | **unset** |
| Pools / drawings | No deploy-side changes |

---

## 5. Live audit monitor (P1HF-E)

| Item | Value |
|------|--------|
| Dir | `hedge_line_manager_v1/reports/live_audit_runtime_p1hfe/` |
| Log | `monitor_20261204T133322Z.log` |
| Tail PID | **2529153** |
| Journal PID | **2529107** |
| Status poll PID | **2529108** |
| Detail | `live_audit_runtime_p1hfe/LIVE_AUDIT_MONITOR_STATUS.md` |

---

## 6. Interactive performance (reference — not re-benchmarked this deploy)

| Action | Reference (pre–P1HF-E deploy era) |
|--------|-------------------------------------|
| START | ~**3.73 s** |
| AMEND | ~**2.08–2.62 s** |
| CANCEL | ~**1.54 s** |

No intentional change to personal START/AMEND/CANCEL hot paths in P1HF-E diff; observe on next operator actions.

---

## 7. g15 latency comparison (unchanged historical)

| Metric | g15 |
|--------|-----|
| Exchange fill → audit end | ~**4.6 s** |
| `setup_lock_hold_ms` | **4573** |
| WS-first promotion | verified |
| Autonomous writes | **0** |

Post-deploy fills: compare using P1HF-E `wall_utc` / `meta.queue_wait_ms` without double-counting (see monitor doc).

---

## 8. Risks / next steps

1. **Live latency** not re-measured until next personal fill on `b1b99fd1`.  
2. Priority position-fast-path assumes WS ownership proof **precedes** REST position read — incorrect match still blocked at WS layer.  
3. Production restart completed; operator may trade when ready; monitor captures evidence read-only.

**Rollback:** `systemctl --user restart` after checkout `cf5374fb` (loses P1HF-E priority path only).