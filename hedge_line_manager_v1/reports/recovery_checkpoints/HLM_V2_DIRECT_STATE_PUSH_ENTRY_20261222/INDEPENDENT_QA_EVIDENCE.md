# HLM_V2_DIRECT_STATE_PUSH_ENTRY — Independent QA evidence

**Status:** `HLM_V2_DIRECT_STATE_PUSH_ENTRY_DEV_VERIFIED` (agent-local gates; live performance acceptance pending)  
**Operating mode:** CONTROLLED · DEV_ONLY  
**Parent baseline:** `8daafd485111e55d1edff2ce0b0400827e99d69f` (`8daafd48`)  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-direct-state-push-entry-dev`  
**Branch:** `feature/hlm-v2-direct-state-push-entry`  
**Production:** unchanged (`spread_recovery_hedge_short_dev`, `dashboard.service` :3000)

## Candidate identity

| Field | Value |
|--------|--------|
| Shared transport | `GET /api/research/hlm/state-events/stream` + `hlm_dashboard_state_events_v1.py` |
| Event schema | `hlm_dashboard_state_event_v1` |
| State payload | `_live_real_state_light` + `apply_projection_to_status_position` (same as UI poll, no REST) |
| First publish hook | `hlm_live_real_worker_bridge_v1.py` after durable persist + `post_fill_reconcile.confirmed` |
| Publish reason (v1) | `post_fill_snapshot_confirmed` |

## Design notes (documented for follow-up)

1. **Entry push updates existing entry overlays** — `__researchApplyHlmEntryLineFromPushedState` patches `long_limit_real` / `long_limit_prepared` prices in pane overlays; it does not create new overlay records.
2. **Overlay creation remains on existing path** — full overlay composition still flows through `/api/research/overlays` on poll/refresh; SSE path skips overlay HTTP by design.
3. **Trade-generation authority** — events carry `trade_generation` and `state_revision`; client applies `shouldApplyIncomingRealState` / monotonic `seq`. Future additional publish sites must preserve generation/session identity in the shared publisher.
4. **Live performance acceptance** — **outstanding** (no REAL browser START on this worktree bytes in this finalization).

## Exclusions verified

No trading logic, accounting, pool, orderbook, delta, deploy, restart, or exchange writes.

## Automated regression (executed 2026-12-22 UTC)

From `dashboard/` with `PYTHONPATH=../src:.`:

```bash
python -m pytest research_charts/tests/test_hlm_dashboard_state_events_v1.py -q
# 3 passed

python -m pytest research_charts/tests/test_hlm_trading_box_v2_authority_v1.py -q
# 9 passed

node tests/test_hlm_dashboard_state_push_client_v1.js
# OK
```

## Verdict

**DEV_VERIFIED** for isolated feature-branch candidate. Integration to production lineage and live performance sign-off are **not** part of this assignment.