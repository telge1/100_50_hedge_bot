# Recovery checkpoint — P1HF-H hedge safety & Order Lab readiness

**Tag:** `HLM_P1HFH_HEDGE_EXECUTION_SAFETY_AND_ORDER_LAB_READY`  
**Prior:** `HLM_P1HFG_INITIAL_HEDGE_AND_PARTIAL_TP_LIFECYCLE_PASS` @ `7f6cb941`  
**Production:** `b1b99fd1` / PID **2529005** unchanged  

## Tests

```bash
cd dashboard && PYTHONPATH=research_charts:.. python -m pytest \
  research_charts/tests/test_hlm_p1hfh_hedge_execution_safety_v1.py \
  research_charts/tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py \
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

**Expected:** 76 passed.

## Personal REAL still required

- Lab **U-M** Short Partial TP Market (see `hedge_line_manager_v1/docs/HLM_P1HFH_LAB_U_SHORT_PARTIAL_TP_MARKET_PERSONAL_REAL.md`)

## Reports

- `HLM_P1HFH_HEDGE_EXECUTION_SAFETY_AND_ORDER_LAB_READY.md`