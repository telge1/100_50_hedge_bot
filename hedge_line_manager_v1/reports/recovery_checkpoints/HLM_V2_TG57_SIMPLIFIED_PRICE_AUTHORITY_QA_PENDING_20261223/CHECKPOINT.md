# HLM_V2_TG57 — simplified BE exit price authority (QA_PENDING)

**Status:** `TG57_SIMPLIFIED_PRICE_AUTHORITY_QA_PENDING`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · APPROVED_MINIMAL_IMPLEMENTATION  
**Baseline:** `5e6ac3d14cf3e72fe4bfb35483a21b645ec96339` (tag `HLM_V2_LONG_TG56_BE_EXIT_PRICE_AUTHORITY_DEV_VERIFIED_20261223`)  
**Plan:** `spread_recovery_hedge_short_dev/hedge_line_manager_v1/reports/log_audit_TG57_20261223/01_TG57_SIMPLIFIED_PRICE_AUTHORITY_PLAN.md`  
**Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg57-minimal-session-persist-wt-20261223`

## Runtime files (3)

| File | Role |
|------|------|
| `hlm_live_real_worker_bridge_v1.py` | WS ingest field patch (no `exit_legs`); post-fill + closure owned-diff persist |
| `hlm_live_real_exit_lifecycle_v1.py` | Dynamic `build_real_exit_levels`: override planner input, else `confirmed_price` |
| `hlm_live_real_session_v1.py` | Remove exit-state mirror on operator drag |

## No commit

Await independent QA per assignment.