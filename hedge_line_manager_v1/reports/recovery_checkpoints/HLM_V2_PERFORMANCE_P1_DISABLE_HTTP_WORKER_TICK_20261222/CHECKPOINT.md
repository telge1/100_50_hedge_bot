# PERFORMANCE_P1_DISABLE_PERIODIC_HTTP_WORKER_TICK

| Item | Value |
|------|--------|
| Isolated worktree | `/home/telgenbuescher/git_worktrees/hlm-v2-performance-p1-dev` |
| Branch | `feature/hlm-v2-performance-p1-dev` |
| Baseline | `1ad59428` (post overlay DEV_VERIFIED; production root untouched) |
| Pre-tag | `recovery-pre-performance-p1-disable-http-worker-tick-1ad59428-20261222T1030Z` |

## TG32 historical context (`6c9ddcc4`)

TG32 wired dashboard **full state** refresh to run worker accounting when `worker_tick` is requested. Autonomous fill path + explicit ticks remain; P1 removes **redundant periodic HTTP** `worker_tick: true` every 20s while keeping the 20s full-state poll and 40s full refresh.

## Functional diff

Single line in `hlm_hedge_manager_v1.js` `_realWorkerPollTimer`: `worker_tick: true` → `worker_tick: false`.

Regression static test `test_hlm_p5a_ensure_real_poll_cadence_v1.py` updated to require `worker_tick: false` on the 20s block.