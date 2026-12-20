# HLM V2 TG28-B2 — BE exit drag session mutate (2026-12-20)

## Problem

BE LONG TP / SHORT SL operator drags persisted via full-document `save_real_session` after exchange while the worker advanced `state_revision` — same stale-session class as TG28 Initial TP (pre TG28-B).

`handle_exit_chart_event` returned `success: True` when `live_real_exit_drag` failed.

## Correction

- `HlmLiveRealSession.execute_exit_drag`: after exchange OK, `mutate_real_session` patches the full merged `exit_legs` map for **one** leg + manual override metadata; preserve the other leg.
- Reuse `project_confirmed_be_exit_leg_to_exit_state` (`save_exit_state`) for exit_state alignment.
- Response: `exchange_succeeded`, `session_persist`, `projection`, `projection_ok`, `state_revision`; exchange success not downgraded on projection-only issues.
- `handle_exit_chart_event` BE drag: `success` from `real_exit_drag`; revert optimistic exit_state on exchange failure.

## Preserved

- TG28-A reconcile classification.
- TG28-B Initial TP operator mutate (`a9df63aa`).

## Pre-recovery tag

`recovery-pre-hlm-tg28-b2-be-exit-drag-session-mutate-20261220T1420Z` → `a9df63aa`

## Verification (local)

```bash
dashboard/.venv_test/bin/pytest \
  dashboard/research_charts/tests/test_hlm_tg28_a_exit_drag_reconcile_classification_v1.py \
  dashboard/research_charts/tests/test_hlm_tg28_b_initial_long_tp_operator_session_mutate_v1.py \
  dashboard/research_charts/tests/test_hlm_tg28_b2_be_exit_drag_session_mutate_v1.py -q
```

## Operator browser matrix (decisive acceptance; not executed in this commit)

- Concurrent worker revision change during drag.
- Initial TP: two consecutive browser amendments.
- BE LONG TP / SHORT SL: two consecutive browser amendments each.
- Normal worker activity; no artificial flush/prepare/refresh between drags.
- Chart price matches exchange confirmation; latest session preserved; independent leg ownership.

## Rollback

Revert TG28-B2 commit; reset from `recovery-pre-hlm-tg28-b2-be-exit-drag-session-mutate-20261220T1420Z` or preserve tag `HLM_V2_TG28_B_INITIAL_TP_SESSION_MUTATE_DEV_VERIFIED_20261220` baseline chain.

## Deployment

None (operator STOP — no :3000 activation).