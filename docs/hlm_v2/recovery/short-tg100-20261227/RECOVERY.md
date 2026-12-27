# HLM SHORT TG100 production recovery

Date: 2026-12-27

Status: DEPLOYED / FOCUSED_DEV_VERIFIED
OPERATOR_ACCEPTANCE_PENDING

Global Master Development Protocol V1.0.4
HLM Master Operating Protocol V5.5
CONTROLLED / RECOVERY_ONLY

## TG97

Correction of stale emergency-lock persistence during
confirmed flat reconciliation and authorized clean start.

## TG100

Directional Close Rest quantity correction.

LONG primary uses remaining SHORT hedge quantity.
SHORT primary uses remaining LONG hedge quantity.

Observed defect: SHORT primary 500, remaining LONG hedge
125, incorrect Close Rest amendment to 500.

Focused candidate regression: 8 passed.
Extended baseline and candidate: 28 passed, 2 failed.
Existing component failures remain documented.

No claim of complete regression acceptance.

## Runtime snapshot

Five production source files captured against TG81:
three TG97/TG100 functional files and two chart files.

Chart files are captured as production snapshot material,
not independently verified new functional corrections.

Historical recovery documents remain unchanged.

Three non-runtime documentation differences are excluded:
ToDo.md and two historical TG50 evidence files.

## Deployment evidence

Dashboard health PASS.
Dashboard PID after deployment: 3859137.
Orderbook collector PID: 956039, unchanged.

Generation 101, SHORT primary, flat reconciled.
No active real session or emergency lock at deployment.

Dashboard shutdown timeout remains a separate issue.

Corrected TG100 REAL acceptance remains pending.

This checkpoint contains source and QA evidence, not a
backup of live exchange positions, credentials, databases
or current trading session state.
