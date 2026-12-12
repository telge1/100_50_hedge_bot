# HLM unified branch — cumulative deployment manifest

| Order | Capability | Commit | Recovery tag |
|------:|------------|--------|----------------|
| 1 | Order Authority lifecycle independence | `07565e3c` | `recovery-hlm-order-authority-lifecycle-independence-verified-07565e3c` |
| 2 | Close Rest deferred activation | `568e2e4d` | `recovery-hlm-close-rest-deferred-activation-verified-568e2e4d` |
| 3 | Private WS ingestion wake + ingest-first reconcile | `d23ea892` | `recovery-hlm-ws-private-ingestion-wake-verified-d23ea892` |

**Baseline:** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` (frozen).

**Production at audit:** MainPID `779586`, disarmed, not restarted by this change.