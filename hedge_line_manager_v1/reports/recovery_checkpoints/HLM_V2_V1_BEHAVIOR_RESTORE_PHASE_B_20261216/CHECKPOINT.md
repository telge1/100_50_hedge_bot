# HLM V2 V1 behavior restore — Phase B (RESET epoch + post-ack purge)

| Field | Value |
|-------|-------|
| Baseline after Phase A | `4545a8ad` (Phase A drag restore) |
| Recovery pre-tag | `recovery-pre-hlm-v2-v1-behavior-restore-phase-b-20261216T1225Z` |
| Scope | RESET epoch propagation, immediate drawing purge after server ack |

## Changes

- `hlm_safe_reset_setup_v1.py`: `setup_reset_epoch` + `live_setup_reset_authority` on success response
- `hlm_hedge_service_v1.py`: attach reset authority on `hlm_status`
- `hlm_live_service_v1.py`: stamp epoch on live_prepare preview + response authority fields
- `hlm_hedge_manager_v1.js`: per-symbol epoch sync; RESET handler purge + overlay refresh ordering
- `research_charts.js`: `__researchPurgeChartDrawingsLocal` (iframe removeOverlay + symbol clear generation)

## Tests

- `dashboard/research_charts/tests/test_hlm_safe_reset_setup_v1.py` (epoch on response)

## Limitations

- Backend RESET handler latency unchanged; improvement is client post-ack canvas purge only.
- Full `reloadVisible` remains fallback when `chart_reload_recommended` is true.