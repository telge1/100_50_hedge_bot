# HLM V1 P6-WS OBS-B — Authority, recovery, flat, coordinator

**Base OBS-A:** `8d3d27ca`  
**Immutable P6-WS-5:** `aaf5786a`  
**Branch:** `feature/hlm-p6-ws-observability-v1`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-p6-ws-observability-dev`  
**Pre-change tag:** `recovery-pre-hlm-p6-ws-obs-b-20261211T1451Z`

## Scope

Passive tracing only. No authority, accounting, or coordinator decision changes.

- Per-row `message_processing_outcome` for parser-rejected, unowned, stale, duplicate, persist-failed.
- Independent physical idx 1 / idx 2 `position_authority_leg` events.
- Order authority: stale, terminal-regression, duplicate Filled, ownership.
- Execution dedupe CASE A/B/C/D at `_try_apply` precheck. CASE C is diagnosed, **not** resolved (`resolved=false`, `result=proceed`).
- REST execution recovery phases: trigger, deficit, inflight, cooldown, REST start/complete, pagination, per-exec apply, remaining deficit.
- Flat reconciliation wrap around canonical `assess_flat_release_eligibility`.
- Coordinator evaluation (DEBUG) plus existing NORMAL `coordinator_write_gate` denials.
- `exchange_write_audit` states; acknowledgment is not treated as a fill.
- `worker_tick_id` bound on `process_real_worker_tick`.

## Functional blockers (not fixed here)

- CASE C: marker missing / durable ledger present still proceeds to apply (`hlm_worker_engine_v1.py` `_try_apply`). Agent 2 / P6-WS-5A owns the accounting correction.
- Inbound `MESSAGE_QUEUE` overflow can drop trading frames (OBS-A).
- Unresolved accounting after retirement remains a 5A topic; this checkpoint only traces flat eligibility outcomes.

## Tests

`test_hlm_p6_ws_obs_b_v1.py` plus OBS-A and P6-WS-2/3/4 / pre-live trace regressions: pass.
