# HLM Open Orders Transport V1

Date: 2026-12-30

Protocols: Global V1.0.7 / HLM V5.9
Mode: CONTROLLED / DEV_ONLY

## Root cause

DashboardReadonlyRestTransport supplied only the Order
filter, although the REST parser requires both Order
and StopOrder. The executor branch also omitted
the exchange observation timestamp.

## Correction

Delegate fetch_open_orders to the existing
LegacyReadonlyBybitTransport implementation.

No strategy, coordinator, state machine or safety
guard changes. Shared LONG/SHORT transport.

## Technical verification

- Focused baseline: 1 passed, 4 failed.
- Focused candidate: 5 passed, 0 failed.
- Integration baseline: 81 passed, 4 failed.
- Integration candidate: 81 passed, 4 failed.
- Identical existing failure summaries.
- TG28 excluded because of existing collection error.

## Outstanding

Existing worker mock, initial TP placement/amend
and live preview test failures remain unresolved.

Production deployment requires separate approval.
Actual REAL initial TP placement and order cleanup
remain unverified.

Status: DEV_VERIFIED / REAL_ACCEPTANCE_PENDING
