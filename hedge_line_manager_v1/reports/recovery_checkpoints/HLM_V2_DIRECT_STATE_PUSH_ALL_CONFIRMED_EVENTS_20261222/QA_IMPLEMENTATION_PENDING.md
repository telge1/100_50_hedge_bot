# HLM_V2_DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS — QA pending

**Status:** `HLM_V2_DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS_QA_PENDING`  
**Basis:** `9d08fea3` (entry push DEV_VERIFIED)  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-direct-state-push-entry-dev`  
**Protocols:** Global V1.0.2 / HLM V5 / CONTROLLED / DEV_ONLY — no commit, deploy, restart, or exchange writes.

## Implemented (uncommitted)

### Publisher (`hlm_dashboard_state_events_v1.py`)

- `confirmed_content_fingerprint_from_session` / `from_state_body` — revision-only changes do not publish.
- `publish_confirmed_hlm_dashboard_state_after_persist` — in-memory pre-check before light-state build.
- `publish_after_live_real_handler_success` — HTTP mutation path helper.

### Publish sites

| Reason | Location |
|--------|----------|
| `post_fill_snapshot_confirmed` | Worker entry fill (unchanged timing, deduping API) |
| `worker_p1hfg_persist` | After P1HFG `persist_real_session_patch` success |
| `worker_exit_legs_persist` | After ILTP / dynamic BE leg persist |
| `worker_tail_persist` | After tail `persist_real_session_patch` (merged tail patch for pre-check) |
| `live_real_*` | entry_amend, hedge_stop/partial_tp/rehedge/close_rest amend, exit_drag, line_cancel, chart_assign, chart_clear |

### Frontend

- `applyHlmChartsFromPushedState` — entry patch + order_map price/create/remove + `long_tp`/`short_sl` leg prices; exclusivity merges; session-end `_real` strip.
- SSE path calls generalized apply (poll overlay GET still skipped on SSE).

### Automated tests run

- `dashboard/research_charts/tests/test_hlm_dashboard_state_events_v1.py`
- `dashboard/tests/test_hlm_dashboard_state_push_client_v1.js`

## Outstanding for operator QA

- LIVE timing: publish before delayed worker tick end (all event types).
- Browser: new/changed/removed lines without overlay GET; stale generation discarded.
- P1–P4 / relevant HLM lifecycle regression suites per assignment plan.
- Performance acceptance (no push flood on unchanged ticks).