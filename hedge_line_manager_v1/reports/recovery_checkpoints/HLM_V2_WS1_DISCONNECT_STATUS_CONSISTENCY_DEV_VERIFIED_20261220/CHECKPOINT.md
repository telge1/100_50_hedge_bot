# HLM V2 WS-1 — disconnect status consistency (dev verified)

## Scope

- Single writer for legacy `ws` / `streams` offline evidence on disconnect via readiness epoch (`sync_legacy_ws_offline_evidence`).
- Control `asyncio.TimeoutError` uses the same inner reconnect loop as abnormal closure (no escape to autonomous outer loop via `RuntimeError`).
- No new retry layers, preflight changes, deployment, or exchange writes.

## RCA summary

| Failure mode | Loop | Evidence |
|--------------|------|----------|
| Abnormal `ConnectionClosedError` | Inner `HlmWorkerWsClient.run()` | `test_abnormal_closure_reconnects_inside_run_with_backoff` |
| Control / recv `TimeoutError` | Inner (after fix; previously re-raised `RuntimeError` → outer `_run_ws_loop`) | `test_control_timeout_stays_in_inner_reconnect_loop` |
| Stale `ws.authenticated` / `streams.*` on partial disconnect | Deep-merge partial patches | `test_invalidate_clears_stale_legacy_authenticated_and_streams` |

## Rollback

- Pre-change recovery tag: `recovery-pre-hlm-ws1-disconnect-status-consistency-20261220T0815Z` → `5c76cca5`
- TG22 acceptance tags unchanged: `HLM_V2_TG22_CHART_AUTHORITY_ACCEPTANCE_DEV_VERIFIED_20261220` → `0d4e48d3`

## Regression

- `dashboard/research_charts/tests/test_hlm_ws1_disconnect_status_consistency_v1.py`
- Integrated battery gate 9b (includes WS-1 module)
- See `VERIFICATION_EVIDENCE.txt`