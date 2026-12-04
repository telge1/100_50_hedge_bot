# P1HFL-F Live Audit Monitor — ACTIVE

**Status:** `HLM_P1HFLF_MONITOR_ACTIVE`  
**Production code:** `1a220af5` (P1HFL-B + P1HFL-D + P1HFL-E)  
**MainPID:** `2562057` (prior `2542172`)  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` (operator / Cursor)

## JSONL path (canonical)

`dashboard/research_charts/user_data/hlm_live_real_audit_v1/*_live_real_audit.jsonl`

## Baseline (post-deploy UTC ~2026-12-04T15:13:44Z)

| File | Lines |
|------|------:|
| `DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl` | **170** |
| `DOGEUSDT_hlm-dogeusdt-621beba0-live_real_audit.jsonl` | **2** |

## Monitors

| Role | PID file |
|------|----------|
| Audit JSONL tail (filtered) | `tail.pid` |
| journalctl dashboard hedge filter | `journal.pid` |
| Worker status poll (60s) | `status_poll.pid` |

**Snapshot script:** `hedge_line_manager_v1/tools/hlm_p1hfl_live_hedge_audit_monitor.sh`  
**Log pointer:** `current_monitor.log.path`

**Stop:** `kill $(cat tail.pid) $(cat journal.pid) $(cat status_poll.pid) 2>/dev/null`

Prior P1HF-E tails (p1hfe/p1hfd/p1hegl) stopped at deploy.

## Operator watch list

Line assignment · drawing_id · prepared hedge drag · setup trigger price · long fill · WS priority wake · hedge dispatch · position confirmation · hedge create payload · exchange ACK · conditional confirmation · execution_fault · duplicate protection.

## Known stale state (read-only)

`hlm_worker/status.json` still records **execution_fault** `RuntimeError: boom` on `hlm-dogeusdt-baee881d-live` from pre-deploy test artifact — **not** cleared by restart. Verify/clear before personal REAL START if panel shows `FAULT`.

**REAL partial TP line amend:** explicitly **BLOCKED** (`real_partial_tp_amend_blocked_no_safe_path`).