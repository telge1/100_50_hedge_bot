# Recovery checkpoint — P1HE-GL limit create fast path

**Tag:** `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`  
**Prior stable browser tag:** `stable-hlm-real-entry-lifecycle-browser-verified-20261204`  
**Status:** `HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_PASS`

## Code

- `hlm_live_entry_create_confirm_v1.py` — `confirm_entry_limit_create`
- `hlm_live_real_execution_v1.py` — limit create uses open-order confirm, not 8s terminal poll
- `hlm_live_start_timing_v1.py` — START span audit

## Production (unchanged until deploy)

- Code on disk until restart: was `76f65cdf` at GK/GJ verification
- Restart: `systemctl --user restart dashboard.service` (operator-approved only)

## Tests (isolated fake exchange)

```bash
cd dashboard && python -m pytest \
  research_charts/tests/test_hlm_p1hegl_entry_create_confirm_v1.py \
  research_charts/tests/test_hlm_p1hegl_create_fast_path_e2e_v1.py \
  research_charts/tests/test_hlm_p1heg_real_entry_amend_fast_path_v1.py \
  research_charts/tests/test_hlm_p1hegf_entry_cancel_lifecycle_v1.py -q
```

## Report

`hedge_line_manager_v1/reports/HLM_P1HEGL_REAL_LIMIT_ENTRY_CREATE_FAST_PATH_REPORT.md`