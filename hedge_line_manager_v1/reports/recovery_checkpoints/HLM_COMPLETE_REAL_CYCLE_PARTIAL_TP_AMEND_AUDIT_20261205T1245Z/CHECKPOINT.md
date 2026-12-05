# HLM_COMPLETE_REAL_CYCLE_PARTIAL_TP_AMEND_AUDIT — 20261205T1245Z

**Production:** MainPID `2813828` · code `1929e31f` · `HLM_PARTIAL_TP_NATIVE_AMEND=1`  
**Operator window (screenshots):** 2026-12-05 **12:38–12:40 UTC**  
**Full cycle span (telemetry):** **12:34:56Z – 12:40:30Z**

## Artifacts

| File | Content |
|------|---------|
| `files/cycle_audit_extract.jsonl` | Non-timing audit events 12:30–12:41Z |
| `files/cycle_audit_lines_351_390.jsonl` | Raw audit lines for cycle |
| `files/entry_drag_cycle.jsonl` | Entry/hedge drag events 12:30–12:40Z |
| `files/pre_flat_session_snapshot.json` | Session @ flat reconcile backup |
| `files/live_monitor_post_cycle_audit.log` | `hlm_cols_v1_live_monitor.sh` |
| `files/journal_cycle_utc.txt` | systemd journal slice (sparse HLM detail) |

**Audit method:** read-only · `HLM_AUDIT_READ_ONLY=1` · no state/exchange writes · no restart.