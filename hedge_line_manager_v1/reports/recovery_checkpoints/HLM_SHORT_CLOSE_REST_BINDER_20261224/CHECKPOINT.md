# HLM SHORT close-rest create→bind resolver (2026-12-24)

## Baseline

- R24 DEV_VERIFIED: `bfbce18bf3f20f4b3d999ea72d19f8caa6245ca2`
- Pre-recovery tag: `recovery-pre-short-close-rest-binder-bfbce18b-20261224T1600Z`
- Branch: `dev/hlm-v2-short-close-rest-binder-20261224`
- Worktree: `/home/telgenbuescher/git_worktrees/hlm-short-close-rest-binder-dev`

## Scope

Prep-body `side` / `positionIdx` plumbed through execution → bind → resolver. Binder honors explicit empty `open_orders_before` (no refetch when snapshot is empty pre-create).

## Out of scope

Planning, qty math, coordinator, worker, re-hedge, BE, chart, Step 6b.