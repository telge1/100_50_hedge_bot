# HLM V2 TG32 live service accounting completion (2026-12-21)

## Baseline

- Parent: `cc9dfb504b3cdcb5a90a7e59eda1329f16553f08` (TG32 autonomous accounting completion)
- Branch: `hlm-v2`

## Functional change

- `hlm_live_service_v1._live_real_state_full`: mirror autonomous A+B — canonical `worker_state` on flat reconcile (TG mismatch block preserved); worker tick when `real_session_active` **or** `session_accounting_recovery_pending`.
- Session ownership: `hlm_session_owned` uses `hlm_symbol_session_owned` (includes accounting pending).
- R3: TG30 native-exit bind trace excerpt fixture (`tg30_native_exit_bind_trace_excerpt_v1.json`, from preserved RCA chronology).
- R5: split finalize REST recovery tests — incomplete stays pending; complete ledger permits retirement.

## Regression (Gate E option B)

```bash
cd dashboard && PYTHONPATH="../src:.:.." python3 -m pytest \
  research_charts/tests/test_hlm_tg30_native_exit_sync_out_leg_bind_v1.py \
  research_charts/tests/test_hlm_tg32_live_service_accounting_completion_v1.py \
  research_charts/tests/test_hlm_tg32_autonomous_accounting_completion_v1.py \
  research_charts/tests/test_hlm_p6_ws5a_closure_v1.py::test_finalize_incomplete_rest_recovery_stays_pending \
  research_charts/tests/test_hlm_p6_ws5a_closure_v1.py::test_finalize_complete_rest_recovery_permits_retirement \
  research_charts/tests/test_hlm_p6_ws5a_closure_v1.py::test_flat_deficit_defers_generation_archival \
  -q
```

## Operator paths (read-only assessment)

See `VERIFICATION_EVIDENCE.txt` — Flat Recovery / Safe Reset risks remain; minimal plans documented there.

## Deploy

**Not authorized** — no production deployment or REAL rearm.