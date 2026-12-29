# HLM_TIMESTAMP_ALIGNMENT_V1

GLOBAL V1.0.7 / HLM V5.9
CONTROLLED / DEV_ONLY

Central module:
src/hlm/core/timebase.py

Functional QA:
130 passed, 3 pre-existing baseline failures.
Central timebase unit tests:
22 passed.

No new failures in the tested suite.
16 modified files, 2 new files.

Remaining limitations:
Three existing baseline failures.
Remaining WS parsers not migrated.
Full productive runtime acceptance pending.
Strict credential-file isolation not yet verified.
Production deployment not authorized.

## Shared architecture

LONG and SHORT share the direction-independent module:

src/hlm/core/timebase.py

No separate LONG or SHORT timestamp implementation.

Exchange observation timestamps, local receipt timestamps
and monotonic duration measurements remain distinct.

## Known baseline failures

- test_feature_flag_off_uses_legacy_path
- test_legacy_vs_v2_bundle_equivalence
- test_long_hint_without_short_quantity

## Release status

QA_PENDING.

152 passing test executions.
Three documented pre-existing test failures.
No additional failures in the tested regression suite.

Production deployment requires separate operator approval.
