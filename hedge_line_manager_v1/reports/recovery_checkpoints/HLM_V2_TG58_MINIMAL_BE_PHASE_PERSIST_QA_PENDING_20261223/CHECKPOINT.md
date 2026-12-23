# HLM_V2_TG58 — minimal BE phase persistence (QA_PENDING)

**Status:** `TG58_MINIMAL_CORRECTION_QA_PENDING`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · DEV_ONLY  
**RCA:** `TG58_BE_OVERLAY_REGRESSION_ROOT_CAUSE_CONFIRMED`  
**Baseline:** `44a27613a3e95b75e37e2b65b92b7fb48817cbe9` (TG57 DEV_VERIFIED)  
**Pre-change recovery tag:** `HLM_V2_LONG_TG58_BE_PHASE_PERSIST_PRECHANGE_RECOVERY_20261223` → `44a27613` (remote verified)  
**Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg58-minimal-be-phase-persist-wt-20261223`  
**Branch:** `dev/hlm-v2-tg58-minimal-be-phase-persist-20261223`  
**SHORT:** untouched

## Runtime change (1 line)

`dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` — add `"dynamic_exits_armed"` to `_P1HFG_WORKER_OWNED_SESSION_KEYS` (propagates to `_WS_INGEST_SESSION_OWNED_KEYS` and `_CLOSURE_SESSION_OWNED_KEYS`).

## Verification summary

| Gate | Result |
|------|--------|
| Baseline TG61 probe (owned-diff persist → reload → overlays) | **FAIL** pre-fix / **PASS** post-fix (`/tmp/tg58_overlay_probe` pattern) |
| `test_hlm_tg58_minimal_be_phase_persistence_v1.py` | **7/7 PASS** |
| TG55 suite | **PASS** |
| TG56 suite | **PASS** |
| TG57 suites (minimal + simplified + planner) | **PASS** |
| Combined TG55–TG58 batch | **30/30 PASS** |
| Production deploy / restart | **not performed** |

## Evidence

- RCA: `hedge_line_manager_v1/reports/log_audit_TG58_20261223/00_TG58_BE_OVERLAY_REGRESSION_RCA.md`
- Field ownership audit: `01_TG58_BE_FIELD_OWNERSHIP_AUDIT.md` (this checkpoint)
- Tests: `dashboard/research_charts/tests/test_hlm_tg58_minimal_be_phase_persistence_v1.py`

## Await

Independent QA acceptance before commit, tag, or production byte-deploy.