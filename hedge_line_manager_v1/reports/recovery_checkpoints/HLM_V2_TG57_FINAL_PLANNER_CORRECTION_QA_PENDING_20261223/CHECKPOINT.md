# TG57 — final planner correction (QA_PENDING)

**Status:** `TG57_FINAL_PLANNER_CORRECTION_QA_PENDING`  
**Baseline:** `5e6ac3d1`  
**Change:** `build_real_exit_levels` restored to baseline override-only mapping (no confirmed fallback in planner inputs).  
**Preserved:** TG57 persistence (WS/post-fill/closure), chart `confirmed_exit_price` authority, session drag path without exit-state mirror.

**Test:** `test_hlm_tg57_planner_post_fill_be_targets_v1.py` — blocking QA scenario via `plan_real_dynamic_exit_sync`.

No commit.