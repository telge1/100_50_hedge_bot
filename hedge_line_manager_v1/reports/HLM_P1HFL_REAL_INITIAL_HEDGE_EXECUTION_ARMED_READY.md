# HLM P1HF-L — REAL initial hedge execution armed

**Status:** `HLM_P1HFL_REAL_INITIAL_HEDGE_EXECUTION_ARMED_READY`  
**Prior:** `HLM_P1HFK_HEDGE_DEPLOYED_EXECUTION_DISABLED_READY` @ `4d3ff098`  
**Cursor policy:** no exchange writes · first order **only** via personal REAL START

---

## 1. Safety preflight (read-only, 2026-12-04)

| Check | Result |
|-------|--------|
| Open positions DOGEUSDT | **flat** (long 0, short 0) |
| Open orders | **0** |
| `real_session_active` | **false** (both setups) |
| `pending_entry_session_active` | **false** |
| `entry_submit_status` | `ENTRY_POSITION_FLAT_RECONCILED` / idle |
| Symbol guard file | **{}** (no armed symbol) |
| `full_state_inflight` | **false** |
| State backups | checkpoint `HLM_P1HFL_*` + existing `backups/` under `hlm_live_real_exec_v1` |

**Preflight: PASS** — safe to arm gates (no automatic entry).

---

## 2. Execution path inventory (`observe_only=0`)

| Path | Without scope | `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg` |
|------|---------------|----------------------------------------|
| **P1HF-G tick** (hedge open 50%, partial TP U-M, cancel long-flat) | via `HLM_HEDGE_EXECUTION_ENABLED=1` | **allowed** |
| `activate_deferred_orders` (re-hedge, close-rest, …) | would run | **blocked** |
| `sync_dynamic_exits_to_real_exchange` (full long TP / short SL drag) | would run | **blocked** |
| `reconcile_initial_long_tp_setup_completion` | would run | **blocked** |
| Entry START / amend / cancel (REAL arming) | unchanged personal flow | unchanged |
| Combined BE / pools | not HLM hedge worker | unchanged |

Implementation: `hlm_hedge_execution_scope_v1.py` + worker bridge guards + `should_auto_submit_line` blocks.

**Deployment blocked** if scope omitted while `HLM_HEDGE_EXECUTION_ENABLED=1` (defaults to `initial_p1hfg`).

---

## 3. Runtime activation

Drop-in: `~/.config/systemd/user/dashboard.service.d/hlm-p1hfl-real-initial-hedge-execution.conf`

```
HLM_HEDGE_EXECUTION_ENABLED=1
HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg
HLM_AUTONOMOUS_OBSERVE_ONLY=0
```

Unchanged: `HLM_LIVE_USER_REAL_ARMED=1`, `HLM_LIVE_REAL_WRITES=1`, `HLM_AUTONOMOUS_WORKER_ENABLED=1`.

Restart: `systemctl --user restart dashboard.service`

---

## 4. Binding REAL lifecycle (operator)

1. Personal **REAL START** → Long Limit (Variant A).  
2. **Confirmed long fill** (REST/WS) before hedge.  
3. **Hedge Short Stop Market 50%** (Lab C path).  
4. **Confirmed hedge fill** → **Short Partial TP Market** 50% of actual hedge fill (Lab U-M).  
5. Long flat externally → **cancel** owned hedge opening conditionals; confirm book; **UNKNOWN** → no blind retry.  
6. **SHORT_WITHOUT_LONG** → critical panel state; block further opens.

### Exchange race (documented)

Short conditional may still exist/trigger after external long flat until owned cancel confirms. Not atomic on Bybit — mitigated, not eliminated.

---

## 5. Live audit monitor

```bash
bash hedge_line_manager_v1/tools/hlm_p1hfl_live_hedge_audit_monitor.sh
```

Watch: long entry, fill, WS, hedge submit/ACK/fill, partial TP, remaining short, writes count, ownership, duplicate protection, cancel-on-long-flat.

Audit JSONL: `dashboard/research_charts/user_data/hlm_live_real_exec_v1/*_live_real_audit.jsonl`

---

## 6. Fill evidence gaps

Partial TP **fill tier** still UNARCHIVED in matrix — capture on this authorized cycle if desired (operator export, not Cursor).

---

## 7. Not enabled

Close rest, re-hedge, combined BE, automatic full exit sync, initial long TP auto-completion via worker.