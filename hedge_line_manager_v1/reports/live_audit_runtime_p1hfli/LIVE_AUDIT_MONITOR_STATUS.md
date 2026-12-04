# P1HFL-I Live Audit Monitor — ACTIVE

**Status:** `HLM_P1HFLI_MONITOR_ACTIVE`  
**Production commit:** `66e6f552` (P1HFL-H + H1 + I safety gate)  
**MainPID:** `2577655` (prior `2562057`)  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` (operator / Cursor)

## JSONL path

`dashboard/research_charts/user_data/hlm_live_real_audit_v1/*_live_real_audit.jsonl`

## Baseline (post-deploy UTC 2026-12-04T15:55:28Z)

Record line counts at deploy in operator journal; tails append from EOF.

## Monitors

| Role | PID file |
|------|----------|
| Audit JSONL tail (filtered) | `tail.pid` |
| journalctl dashboard hedge filter | `journal.pid` |
| Worker status poll (60s) | `status_poll.pid` |

**Log pointer:** `current_monitor.log.path`

**Stop:** `kill $(cat tail.pid) $(cat journal.pid) $(cat status_poll.pid) 2>/dev/null`

Prior **P1HFL-F** monitor stopped at P1HFL-I deploy.