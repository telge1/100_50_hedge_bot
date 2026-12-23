# HLM_V2_TG53_REAL_STATE_POLL_LIFECYCLE — DEV_VERIFIED

- **Marker:** `HLM_V2_TG53_REAL_STATE_POLL_LIFECYCLE_DEV_VERIFIED_20261223`
- **Branch:** `dev/hlm-v2-tg53-real-state-poll-lifecycle-20261223`
- **Parent baseline:** `6620ce0ae0d342f992a0f5609891be7a9a4d625b` (R11 diagnostics)
- **Scope:** Plan A only — idempotent `ensureRealPoll`, pending START in-flight, START correlation guards
- **Plan B (startup authority):** **not** in this commit — separate follow-up (`READY_FOR_STARTUP_AUTHORITY_MINIMAL_CORRECTION`)
- **Production deploy (Plan A JS):** **NOT deployed** in this finalization
- **Independent QA:** `09_TG53_REAL_STATE_POLL_START_CORRELATION_REVERIFICATION.md`

## Runtime manifest

| Path | SHA256 |
|------|--------|
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `5e30435563884d05e82ab33a6487ebdb42f91c8639d337922a26d815d8d2da97` |

See `manifests/tg53_real_state_poll_lifecycle_runtime.sha256`.

**Rollback @ `6620ce0a`:** `baa6fd2130458d9461aeb63e5bfab59642308b586b892ecc5e54803691acd5a0`

## Tests (finalization re-run)

- `node dashboard/tests/test_hlm_tg53_real_state_poll_lifecycle_v1.js` — PASS
- `pytest dashboard/research_charts/tests/test_hlm_p5a_ensure_real_poll_cadence_v1.py::test_tg53_idempotent_poll_symbol_and_coordination` — PASS
- Known baseline failure (unchanged): `test_refresh_coalescing_unchanged` @ `6620ce0a`

## Recovery tags (see finalization commit message)

- Pre: `recovery-pre-hlm-v2-tg53-real-state-poll-lifecycle-6620ce0a-20261223T114800Z`
- DEV_VERIFIED: `HLM_V2_TG53_REAL_STATE_POLL_LIFECYCLE_DEV_VERIFIED_20261223`
- Post: `recovery-post-hlm-v2-tg53-real-state-poll-lifecycle-<FINAL_SHA>-20261223T114800Z`