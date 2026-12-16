# HLM V2 P1 final QA delta checkpoint (2026-12-16)

| Field | Value |
|-------|-------|
| Parent P1 commit | `5a9389b3372ccd105fee82d5fb2b7f16ed556f2b` |
| Branch | `feature/hlm-modular-v2-v1` |
| Scope | P1 preview-sync QA delta only (DISARMED drag policy, assign client guards, metrics, unshare pytest gate) |

## Corrections

1. **DISARMED drag authorization** — `effective_disarmed_for_preview_geometry()` + `assess_drag_exchange_followup()` excludes expected disarmed arm blockers (`REAL_EXECUTION_NOT_ARMED`, etc.); coordinator `error` and missing setup identity remain fail-closed.
2. **Assign client** — canonical FULL suppressed only after successful chart assign; failure path schedules canonical recovery; bounded post-assign status refreshes (3.2s / 6.5s / 10s) compare lifecycle captured before assign.
3. **Metrics** — `test_p1_assign_drag_perf_regression_v1.py` counts FULL (finalize + readiness refresh), bundles, transport, `sync_now`, saves; baseline = explicit `live_preview_sync`, candidate = first chart assign + scheduled background FULL.
4. **Network isolation** — `hedge_line_manager_v1/tools/hlm_v2_pytest_unshare_network_isolated_v1.sh` (`unshare -rn`, loopback up).

## Validation (this checkpoint)

| Gate | Result |
|------|--------|
| P1 focused pytest + node logic | PASS |
| `tests/hlm_v2` non-browser (`-k 'not browser'`) via unshare script | **750 passed** |
| Mandatory legacy regression gates | **111 + 62 + 49 PASS** |

## Rollback

```bash
git checkout 5a9389b3372ccd105fee82d5fb2b7f16ed556f2b
```

Or checkout the pre-QA recovery tag `recovery-pre-hlm-v2-p1-final-qa-delta-20261216T1142Z`.

## Out of scope (unchanged)

No production deploy/restart, no exchange writes, no authority/coordinator redesign.