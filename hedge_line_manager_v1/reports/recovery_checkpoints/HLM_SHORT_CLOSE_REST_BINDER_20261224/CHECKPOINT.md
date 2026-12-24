# HLM SHORT close-rest create→bind resolver (2026-12-24)

## Baseline

- R24 DEV_VERIFIED: `bfbce18bf3f20f4b3d999ea72d19f8caa6245ca2`
- Pre-recovery tag: `recovery-pre-short-close-rest-binder-bfbce18b-20261224T1600Z`
- Branch: `dev/hlm-v2-short-close-rest-binder-20261224`
- Worktree: `/home/telgenbuescher/git_worktrees/hlm-short-close-rest-binder-dev`

## Scope

Prep-body `side` / `positionIdx` plumbed through execution → bind → resolver. Binder honors explicit empty `open_orders_before` (no refetch when snapshot is empty pre-create).

## Candidate

- Commit: `e2c53c44f73018e8a4beacb20c1da0f189e28fca`
- QA_PENDING tag: `qa-pending-short-close-rest-binder-bfbce18b-20261224`

## Verification

- `test_hlm_automatic_close_rest_v1.py`: 10/10 PASS (LONG+SHORT bind, negative rows, persist reload)
- R24 255 nodes: 248 + 7 Step7 = **255/255 PASS** (`/tmp/close-rest-binder-regression-verify/r24-255.log`)

## Out of scope

Planning, qty math, coordinator, worker, re-hedge, BE, chart, Step 6b.