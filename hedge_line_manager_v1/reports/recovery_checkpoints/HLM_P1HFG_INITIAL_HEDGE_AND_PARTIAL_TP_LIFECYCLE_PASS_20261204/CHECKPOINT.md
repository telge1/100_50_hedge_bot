# Recovery checkpoint — P1HF-G initial hedge + partial TP

**Tag:** `HLM_P1HFG_INITIAL_HEDGE_AND_PARTIAL_TP_LIFECYCLE_PASS`  
**Prior:** `HLM_P1HFF_NATIVE_HEDGE_ATTACHED_TP_CAPABILITY_AUDIT_COMPLETE` · `HLM_P1HFE_DEPLOYED_PRIORITY_FILL_LIVE_AUDIT_READY`  
**Entry freeze:** unchanged  
**Production PID:** unchanged · observe-only · hedge gate default **off**

## Enable hedge writes (fake / staging only)

```bash
export HLM_HEDGE_EXECUTION_ENABLED=1
# still requires HLM_LIVE_MOCK_EXECUTION=1 OR full REAL dual consent
```

## Tests

```bash
cd dashboard && PYTHONPATH=research_charts:.. python -m pytest \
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

## Report

`hedge_line_manager_v1/reports/HLM_P1HFG_INITIAL_HEDGE_AND_PARTIAL_TP_LIFECYCLE_PASS.md`