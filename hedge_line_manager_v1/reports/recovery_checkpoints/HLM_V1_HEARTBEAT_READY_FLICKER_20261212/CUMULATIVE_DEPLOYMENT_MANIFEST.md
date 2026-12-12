# HLM unified branch — cumulative deployment manifest

| Order | Capability | Commit | Recovery tag |
|------:|------------|--------|----------------|
| 1 | Order Authority lifecycle independence | `07565e3c` | `recovery-hlm-order-authority-lifecycle-independence-verified-07565e3c` |
| 2 | Close Rest deferred activation | `568e2e4d` | `recovery-hlm-close-rest-deferred-activation-verified-568e2e4d` |
| 3 | Private WS ingestion wake + ingest-first reconcile | `8ab548c9` | `recovery-hlm-ws-private-ingestion-wake-verified-8ab548c9` |
| 4 | Immediate initial LONG TP operator amend | `708fbad5` | `recovery-hlm-initial-long-tp-operator-amend-verified-708fbad5` |
| 5 | Native amend overlay rebound guard | `f1be531c` | `recovery-hlm-native-amend-overlay-rebound-verified-f1be531c` |
| 6 | Cooperative yield unified compatibility (operator lock handoff) | `8f82131f` | `recovery-hlm-cooperative-yield-unified-compatibility-verified-a5c01503` (points at `8f82131f`) |
| 7 | Normal heartbeat READY flicker fix | `3e1b00d8` | `recovery-hlm-heartbeat-ready-flicker-verified-3e1b00d8` |

**Baseline:** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` (frozen).

**Production at audit:** MainPID `779586`, disarmed, not restarted by this change.