# HLM Direct Line Commit P1D — shared writer lock (2026-12-13)

## Limited status

**`HLM_DIRECT_LINE_COMMIT_P1D_DEV_VERIFIED`**

## Candidate

**`e6e32f6ee31651f9710e9990316299bdabe7f054`**

Tag: `HLM_DIRECT_LINE_COMMIT_P1D_DEV_VERIFIED_20261213`

## Parent

| Role | Ref |
|------|-----|
| Base | `159c07ba81b64c1b3faa39c06ed3bb3ef1f28f38` (P1C) |
| Pre-change tag | `recovery-pre-hlm-direct-line-commit-p1d-20261213T134141Z` |

## Correction

`_persist_after_full_validate` in `hlm_live_sync_coordinator_v1.py`:

- FULL validate / REST **outside** `serialized_setup`.
- Persist window **inside** `serialized_setup(symbol, live_setup_id, blocking=True)` (same RLock as prepared-local drag).
- Under lock: reload preview, validate symbol/`live_setup_id`, validate captured RESET epoch, revision CAS + `save_preview` atomic replace, or diagnostic-only merge onto newer revision.
- Superseded RESET epoch or missing preview → discard stale validation result.

## Tests

**31 passed** in 2.22s (`evidence/direct_line_commit_focused_tests.txt`) — includes P1C race tests + P1D lock/epoch/REST assertions.

## Runtime

P1D byte delta: `deploy_runtime_delta.sha256` (1 module).

Cumulative DISARMED production surface (post-P1D deploy): 3 Python modules — see `deploy_runtime_cumulative.sha256`.

## Out of scope

No deploy, restart, REAL, RESET, exchange writes, pool changes.