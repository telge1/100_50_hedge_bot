# Cumulative deployment manifest (candidate, not deployed)

| Role | SHA / tag |
|------|-----------|
| Production (disarmed) | MainPID **779586** — not updated |
| Prior unified candidate (OA lifecycle) | `07565e3c` — `recovery-hlm-order-authority-lifecycle-independence-verified-07565e3c` |
| Pre-change (Close Rest scope) | `recovery-pre-hlm-close-rest-deferred-activation-20261212T1225Z` → `07565e3c` |
| Post-change (Close Rest scope) | *(after commit)* |
| Frozen REAL baseline (untouched) | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` |

## Stack preserved

Position Authority (`96b39182+`), Order Authority lifecycle (`07565e3c`), ownership, execution accounting recovery — unchanged contracts.

## Functional delta vs `07565e3c`

Close Rest trigger crossing deferred and re-evaluated; no permanent `close_rest_already_handled` on crossed-only state; PA qty for close-rest size; generation/flat abort.

## Operator actions not performed

No deploy, restart, REAL arming, exchange writes, production session edits.