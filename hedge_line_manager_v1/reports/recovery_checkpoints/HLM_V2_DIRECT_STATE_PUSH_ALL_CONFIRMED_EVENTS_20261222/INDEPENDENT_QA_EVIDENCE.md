# HLM_V2_DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS — Independent QA evidence

**Verdict:** `HLM_V2_DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS_DEV_VERIFIED`  
**Mode:** CONTROLLED · DEV_ONLY  
**Parent baseline:** `9d08fea3` · tag `HLM_V2_DIRECT_STATE_PUSH_ENTRY_DEV_VERIFIED_20261222`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-direct-state-push-entry-dev`  
**Branch:** `feature/hlm-v2-direct-state-push-entry`  
**Production:** unchanged (`spread_recovery_hedge_short_dev`, `dashboard.service` :3000)

## Candidate scope (verified)

- Confirmed-state publish at worker persist hooks + live HTTP mutation successes (single SSE publisher, content fingerprint dedup).
- Generalized `applyHlmChartsFromPushedState` from pushed light state (no overlay GET on SSE).
- Closure cleanup: remove `long_tp` / `short_sl` plus `*_real` when session inactive on push.

## Backend independent QA

**PASSED** — publisher hooks, dedup, fan-out; no trading/accounting changes.

## Frontend independent QA

**PASSED** — including closure-cleanup correction (`long_tp` / `short_sl` on inactive push).

## Automated regression (2026-12-22)

See `REGRESSION_TEST_EVIDENCE.md`:

| Battery | Result |
|---------|--------|
| `test_hlm_dashboard_state_events_v1.py` | 6 passed |
| `test_hlm_trading_box_v2_authority_v1.py` | 9 passed |
| TG44 pending-intent + amend-race (9 modules) | 79 passed, 5 skipped |
| push-client + chart P1–P4 (Node) | all PASS |

Closure-fix re-run: push-client + P1–P4 **PASS** (documented in `CLOSURE_CLEANUP_FIX_QA_PENDING.md`).

## Explicit pending (not blocking DEV_VERIFIED)

- **Browser live-performance acceptance** — outstanding.
- **REAL exchange execution sign-off** — outstanding.
- **Merge to `hlm-v2` / production integration / deploy / restart** — not authorized.

## Exclusions confirmed

No trading logic, accounting, pool, orderbook, delta, deploy, restart, or exchange writes in this candidate.