# Recovery checkpoint — P1HF-E priority fill processing

**Tag:** `HLM_P1HFE_PRIORITY_FILL_PROCESSING_PASS`  
**Prior WS-first live tag:** `stable-hlm-autonomous-ws-first-live-fill-verified-20261204`  
**Entry freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd`

## Code (fill path)

- `hlm_autonomous_worker_v1.py` — priority wake queue, blocking lock for WS exec, timeline audit
- `hlm_live_pending_entry_v1.py` — `priority_ws_fill` / `background_periodic` fast paths
- `hlm_autonomous_fill_timing_v1.py` — `wall_utc` / `mark_wall`

## Tests

```bash
cd dashboard && python -m pytest \
  research_charts/tests/test_hlm_p1hfe_priority_fill_v1.py \
  research_charts/tests/test_hlm_p1hfd_cancel_outcome_ws_lock_v1.py \
  research_charts/tests/test_hlm_p1hfd_worker_lock_hold_v1.py \
  research_charts/tests/test_hlm_p1hfb_autonomous_worker_v1.py \
  research_charts/tests/test_hlm_p1hegf_entry_cancel_lifecycle_v1.py \
  research_charts/tests/test_hlm_p1hegl_entry_create_confirm_v1.py \
  research_charts/tests/test_hlm_p1hegl_create_fast_path_e2e_v1.py \
  research_charts/tests/test_hlm_p1heg_real_entry_amend_fast_path_v1.py \
  research_charts/tests/test_hlm_p1hege_entry_coordination_v1.py \
  research_charts/tests/test_hlm_p1hegb_entry_overlay_exclusivity_v1.py -q
```

## Reports

- `HLM_P1HFD_WS_FIRST_LIVE_FILL_VERIFICATION_REPORT.md`
- `HLM_P1HFE_PRIORITY_FILL_PROCESSING_PASS.md`

## Production

Unchanged until explicit deploy/restart approval.