# HLM_V2_TG53 — Combined Plan A + Plan B DEV_VERIFIED

- **Markers:** `HLM_V2_TG53_WORKER_STARTUP_AUTHORITY_LIFETIME_DEV_VERIFIED_20261223` · `HLM_V2_TG53_COMBINED_POLL_AND_STARTUP_AUTHORITY_DEV_VERIFIED_20261223`
- **Branch:** `dev/hlm-v2-tg53-worker-startup-authority-lifetime-20261223`
- **Plan A parent:** `d2ef4c96d16ccee83dc0658c4c5725f04b81a740` (tag `HLM_V2_TG53_REAL_STATE_POLL_LIFECYCLE_DEV_VERIFIED_20261223`)
- **Production ref (pre-deploy):** `6620ce0ae0d342f992a0f5609891be7a9a4d625b`
- **Functional recovery baseline:** `23353e0e261bc898e3e58c7ed526f4b3d453960f`
- **Deploy:** **NOT performed** — `READY_FOR_OPERATOR_COMBINED_PRODUCTION_DEPLOYMENT_APPROVAL`

## QA

- Independent: `13_TG53_STARTUP_AUTHORITY_TEST_ISOLATION_REVERIFICATION.md` → `HLM_V2_TG53_WORKER_STARTUP_AUTHORITY_LIFETIME_DEV_VERIFIED`
- Focused battery: **32 passed**
- Resilience: **14 passed / 1** baseline (`test_duplicate_and_out_of_order_websocket_events` @ `d2ef4c96`)
- Plan A SHA256 unchanged: `5e30435563884d05e82ab33a6487ebdb42f91c8639d337922a26d815d8d2da97`

## Production disk read-only (2026-12-23)

- `full_executable_production_runtime.sha256` @ TG52 `23353e0e`: **770/773 OK**; **3 FAILED** = diagnostics supplement paths (expected vs TG52)
- `worker_startup_authority_diagnostics_runtime.sha256` @ `6620ce0a`: **3/3 OK** on production tree

## Manifests

| File | Purpose |
|------|---------|
| `manifests/tg53_combined_three_file_runtime.sha256` | Candidate byte deploy (3 files) |
| `manifests/production_rollback_6620ce0a_three_file.sha256` | Rollback of current production-served trio |

## Recovery tags

See finalization commit message (pre `d2ef4c96`, DEV_VERIFIED ×2, post on final SHA).