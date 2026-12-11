# HLM V1 P6-WS-6A — Controlled observability integration

**Status:** isolated integration only — **no production deploy, restart, or REAL writes**.

## Identities (verified)

| Role | Ref |
|------|-----|
| Functional P6-WS-5B HEAD | `dd8ecc97` (`hlm-p6/latency-development-10c46061`) |
| Observability HEAD | `bbebbd4d` (`feature/hlm-p6-ws-observability-v1`) |
| Common ancestor | `aaf5786a` |
| Integration HEAD | `f1902cc5` (`feature/hlm-p6-ws6-integration-v1`, merge of `dd8ecc97` + `bbebbd4d`) |
| Integration tag | `recovery-hlm-p6-ws6-obs-integration-20261211T1510Z` → `f1902cc5` |
| Integration worktree | `/home/telgenbuescher/git_worktrees/hlm-p6-ws6-integration-dev` |
| Pre-integration tag | `recovery-pre-hlm-p6-ws6-obs-integration-20261211T1504Z` → `dd8ecc97` |
| Protected production | `05cb76dc` |
| Frozen LONG baseline | `0bc51292` |

Source branches `hlm-p6/latency-development-10c46061`, `feature/hlm-p6-ws-observability-v1`, and `feature/hlm-short-s2-v1` were not modified.

## Merge method

`git merge --no-ff --no-commit feature/hlm-p6-ws-observability-v1` onto `dd8ecc97`. Textual merge was clean. Semantic ports were applied on the uncommitted tree before completing the merge commit.

## Conflict-resolution matrix

See operator report. Overlap files were not resolved with ours/theirs.

## CASE C

Restart hydrate (`_load_fills` → `PersistedExecDedupe.mark`) and in-memory ledger-seen union (`_try_apply`) both suppress a second apply. Traces report `resolved=True` with the actual resolver; CLI `case_c_unresolved` counts only `resolved=False`.

## Two-phase retirement

`hlm_flat_accounting_recovery_v1.py` emits `flat_accounting_lifecycle` for pending, START block, recovery attempt, incomplete, and final retirement. `process_real_worker_tick` binds `worker_tick_id` before `maybe_finalize_flat_accounting_recovery_at_worker_tick`.

## Tests

`test_hlm_p6_ws6_integration_v1.py` plus OBS-A/B/C, P6-WS-1..5, 5A, 5B, execution-trace, native-amend: **128 passed**.

## Rollback

- Integration result: `recovery-hlm-p6-ws6-obs-integration-20261211T1510Z` (`f1902cc5`).
- Pre-integration 5B: `recovery-pre-hlm-p6-ws6-obs-integration-20261211T1504Z` (`dd8ecc97`).
- Do not move production `05cb76dc` or personally verified `0bc51292`.
