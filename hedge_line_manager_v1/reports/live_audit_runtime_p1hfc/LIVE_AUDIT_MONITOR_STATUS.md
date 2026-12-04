# P1HF-C Live Audit Monitor — ACTIVE (fill verification prep)

**Status:** `HLM_P1HFC_MONITOR_ACTIVE`  
**Production:** `a4d3b10f` · MainPID **`2511164`**  
**Prior tag:** `HLM_P1HFB_DEPLOYED_AUTONOMOUS_OBSERVE_ONLY_READY`  
**Entry freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`  
**Monitor started (UTC):** `2026-12-04T12:46:36Z` (approx)

## Baseline audit JSONL (pre-fill)

| File | Lines |
|------|------:|
| `…/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl` | **66** |
| `…/DOGEUSDT_hlm-dogeusdt-baee881d-live_entry_drag_audit.jsonl` | **14** |
| `…/DOGEUSDT_unknown_entry_drag_frontend_audit.jsonl` | **4** |

No `autonomous_fill_timing` events in baseline (expected — no post-P1HF-B fill yet).

## Background monitors (canonical)

| Process | PID | Role |
|---------|-----|------|
| Audit JSONL tail + awk | **2512419** (children tail **2512427**, awk **2512429**) | see `current_monitor.log.path` |
| journalctl filter | **2512420** (child **2512428**) | same log |

**Log:** see `current_monitor.log.path`

**Stop:** `kill 2512419 2512420`

Stale P1HE-GI / P1HE-GL journal tails were **stopped** before start (read-only cleanup).

## Watch matrix (P1HF-C)

| Signal | Source |
|--------|--------|
| REAL entry START/amend/cancel | journal + `execution_timing` / `live_start_timing` / drag JSONL |
| Private WS / `execution.fast.linear` | journal + `hlm_worker/status.json` |
| Autonomous worker | journal `HLM autonomous` + `autonomous_fill_timing` JSONL |
| Fill timeline T0–T9 | `autonomous_fill_timing.marks_ms` + `meta.exec_time` / `ws_hint` |
| Hedge readiness (diagnostic) | payload `hedge_would_run`, `hedge_readiness` in reconcile out → JSONL |
| Observe-only writes | JSONL `actual_exchange_writes` + journal `BYBIT POST` (worker must stay **0** auto) |
| REST fallback | `meta.ws_hint` false + periodic `autonomous periodic reconcile` journal |

## Operator

Perform personal REAL long flow **when ready** (limit or fill). Monitor appends evidence; **do not** grant `HLM_P1HFC_LIVE_FILL_VERIFIED` until post-run analysis is complete.

**Not required:** open HLM panel for worker/WS (browser independence pre-check passed — see main report).