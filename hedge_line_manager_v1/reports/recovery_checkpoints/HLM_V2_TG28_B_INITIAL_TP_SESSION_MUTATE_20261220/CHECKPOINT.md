# HLM V2 TG28-B — Initial LONG TP operator session mutate (2026-12-20)

## Problem

Operator second Initial LONG TP drag failed with `HlmSessionRevisionStaleError` (4886 < on_disk 4887) after first exchange-confirmed amend while worker/advanced session revision raced operator `save_real_session`.

## Correction

- Replace post-exchange `save_real_session(stale_doc)` with scoped `mutate_real_session` (Partial TP bind pattern) in `execute_initial_long_tp_operator_amend`.
- Require preview/chart projection outcome; do not swallow projection errors.
- Return `state_revision`, `preview_revision`, `exchange_succeeded`, `projection_ok`; do not mark exchange rejected when projection alone fails.

## Pre-recovery tag

`recovery-pre-hlm-tg28-b-initial-tp-session-mutate-20261220T1352Z` → `39e67392`

## Verification (local)

```bash
dashboard/.venv_test/bin/pytest \
  dashboard/research_charts/tests/test_hlm_tg28_b_initial_long_tp_operator_session_mutate_v1.py \
  dashboard/research_charts/tests/test_hlm_tg28_a_exit_drag_reconcile_classification_v1.py \
  dashboard/research_charts/tests/test_hlm_tg24_b_initial_long_tp_exit_legs_persistence_v1.py -q
```

## BE follow-up (report only; not in this commit)

`HlmLiveRealSession.execute_exit_drag` still uses `save_real_session` after exchange — same defect class as pre-fix Initial TP. Await operator approval before BE scope expansion.

## Rollback

Revert TG28-B commit; keep tag `recovery-pre-hlm-tg28-b-initial-tp-session-mutate-20261220T1352Z`.