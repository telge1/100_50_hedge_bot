# Regression test evidence — all confirmed events (QA)

**Executed:** 2026-12-22  
**Mode:** CONTROLLED · DEV_ONLY · read-only QA (no code edits during run)  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-direct-state-push-entry-dev`  
**Git tip:** `0d0ba665` + uncommitted candidate diff  
**Functional baseline ref:** `9d08fea3` (`HLM_V2_DIRECT_STATE_PUSH_ENTRY_DEV_VERIFIED`)  
**Plan:** `MINIMAL_PLAN__DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS.md` §5 + entry `INDEPENDENT_QA_EVIDENCE.md`

## Command environment

```text
cd dashboard
PYTHONPATH=../src:.
python -m pytest …   # project .venv when present
node dashboard/tests/…  # from repo root
```

## Results

| Suite | Command / module | Result |
|--------|------------------|--------|
| State-events publisher | `test_hlm_dashboard_state_events_v1.py` | **6 passed** |
| Trading-box authority | `test_hlm_trading_box_v2_authority_v1.py` | **9 passed** |
| TG44 pending-intent + amend-race battery | 9 modules (see R2 QA report) | **79 passed, 5 skipped** |
| Push client wiring | `test_hlm_dashboard_state_push_client_v1.js` | **PASS** |
| Chart P1 | `test_hlm_chart_p1_symbol_scoped_refresh_v1.js` | **PASS** |
| Chart P2 | `test_hlm_chart_p2_real_state_trailing_v1.js` | **PASS** |
| Chart P3 | `test_hlm_chart_p3_drag_end_overlay_retry_v1.js` | **PASS** |
| Chart P4 | `test_hlm_chart_p4_confirmed_state_refresh_v1.js` | **PASS** |

### Skips (pre-existing, env-gated)

All **5 skips** in `test_hlm_composite_execution_identity_v1.py` —  
`TG44 terminal exchange evidence not in workspace` (same as TG44 R2 independent QA on isolated worktree).

## Failures vs baseline `9d08fea3`

**None.** No baseline re-run required.

## Not executed (out of scope per operator)

- Browser / REAL / live performance acceptance  
- Commit · push · deploy · production restart  

**STOP** — automated regression battery complete; status remains `HLM_V2_DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS_QA_PENDING` for operator browser/REAL sign-off.