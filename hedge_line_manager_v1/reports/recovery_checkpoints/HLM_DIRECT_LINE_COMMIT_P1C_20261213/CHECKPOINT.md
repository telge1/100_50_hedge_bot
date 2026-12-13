# HLM Direct Line Commit P1C — sync coordinator revision guard (2026-12-13)

## Limited status

**`HLM_DIRECT_LINE_COMMIT_P1C_DEV_VERIFIED`**

- Closes proven lost-update path in `hlm_live_sync_coordinator_v1` (`schedule_full_validate`, `run_full_validate_now`).
- Focused regression + existing Direct Line Commit suite: **27 passed** (`evidence/direct_line_commit_focused_tests.txt`).
- **No** production deploy / restart / REAL / RESET / exchange writes.

## Parent / production context

| Role | Ref |
|------|-----|
| Deployed DISARMED runtime (unchanged by this task) | `71ad32aa2ac12f2ac6ac2b2b78c75ba6b8dee2b1` |
| Deploy checkpoint | `HLM_DIRECT_LINE_COMMIT_PRODUCTION_DEPLOY_DISARMED_20261213` |
| Pre-change recovery tag | `recovery-pre-hlm-direct-line-commit-p1c-20261213T133426Z` |

## Correction

1. **`save_preview`**: optional `allow_unchanged_revision` with `expected_revision` CAS (no revision regression; unchanged revision allowed for diagnostic-only coordinator writes).
2. **`_persist_after_full_validate`**: capture `base_revision` at load; persist with revision guard; on stale CAS reload authoritative preview, `merge_full_validate_diagnostics_onto_authoritative`, retry CAS once.
3. **`merge_full_validate_diagnostics_onto_authoritative`**: copy FULL-finalize blockers / exchange_sync / sync_state / non-price line fields only; never replace configured trigger prices or `live_line_ref`.

No setup lock held across REST; no new queues or coordinators.

## Runtime delta (next deploy candidate surface)

See `deploy_runtime_delta.sha256` (3 Python modules).

## Tests

- `dashboard/research_charts/tests/test_hlm_direct_line_commit_p1c_v1.py` — immediate + debounced FULL validate vs rev-29 drag (Events, no sleeps).

## Pool / REAL

No pool modules touched. Active REAL execution paths unchanged (coordinator guard applies only to prepared-local revision races on background FULL validate).