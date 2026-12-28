# TG104 Flexible Entry and LIVE Assignment

Date: 2026-12-28 UTC

Status: DEV_RECOVERY / ACCEPTANCE_PENDING

Global protocol: V1.0.4
Canonical HLM protocol: V5.5
Mode: CONTROLLED

Parent recovery: 527f65172edf6a6b2e83bb8dd7ec968ce8ad44cb
Parent tag: HLM_V2_SHORT_TG100_RECOVERY_20261227

## Scope

- LONG and SHORT flexible entry readiness.
- Market and Limit entry validation without prepared lines.
- Entry validation with individually configured hedge lines.
- Promotion of entry-only preview after LIVE line registration.
- Existing order execution architecture preserved.
- No new production modules or synchronization mechanisms.
- No additional safety guards.
- TG103 is not included.
- TG105 multiple simultaneous Partial TP orders is excluded.

## Verification

- Targeted readiness and LIVE assignment: 18 passed.
- LONG and SHORT mock dispatch: 2 passed.
- Existing order comparison: 20 passed, 1 existing failure.
- Lifecycle baseline: 31 passed, 10 failed.
- Lifecycle candidate: 31 passed, 10 failed.
- Identical lifecycle test statuses.
- No new regressions in completed comparisons.
- Offline isolated QA.
- No exchange access.

## Outstanding acceptance

- Existing regression failures remain unresolved.
- Some historical tests use outdated mock interfaces.
- Close-rest cancellation failures remain unclassified.
- Duplicate worker wake safety verification remains incomplete.
- Crossed-trigger behavior requires clarification.
- Complete new LIVE assignment execution with active coordinator.
- Actual entry submission and confirmation verification.
- Independent acceptance.
- Actual exchange execution verification.
- Historical API test collection dependency blocker.

The mock dispatch test does not establish full coordinator
authorization or actual exchange order acceptance.

Production deployment: NOT PERFORMED.
REAL validation: NOT AUTHORIZED.
Production configuration: UNCHANGED.

This checkpoint is a development recovery, not production acceptance.
