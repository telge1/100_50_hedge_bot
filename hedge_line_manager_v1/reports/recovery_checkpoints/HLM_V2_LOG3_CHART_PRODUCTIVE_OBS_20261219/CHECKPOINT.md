# HLM V2 LOG-3 — Productive chart observability

**Assignment:** LOG-3 chart component log + FULL trace routing correction  
**Baseline:** `cc9ca438` (pre-change recovery tag)  
**Mode:** CONTROLLED — tests only, no deploy/restart/exchange writes

## Changes

1. **`chart.log`** — `chart_preview_drag_server_outcome` (server-authoritative drag completion) from preview/drag API path; selective frontend mirror for `hlm_pointer_drag_blocked`, `hlm_preview_drag_http_response`, `drag_release` (tagged `frontend_observed`).
2. **Trace routing** — `resolve_trace_routing_live_setup_id` (explicit body, preview_id, sim_drawing+registry, registry+preview only); `trace_api_roundtrip` clears stale context `live_setup_id` when unresolved.
3. **Trading box** — authoritative card snapshot on accepted server drag outcomes only.

## Regression

```bash
python3 -m pytest dashboard/research_charts/tests/test_hlm_log3_chart_productive_obs_v1.py \
  dashboard/research_charts/tests/test_hlm_execution_trace_v1.py -q
```