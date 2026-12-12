# HLM unified branch — cumulative deployment manifest (complete)

| Order | Capability | Commit | Recovery tag |
|------:|------------|--------|----------------|
| 1 | Order Authority lifecycle independence | `07565e3c` | `recovery-hlm-order-authority-lifecycle-independence-verified-07565e3c` |
| 2 | Close Rest deferred activation | `568e2e4d` | `recovery-hlm-close-rest-deferred-activation-verified-568e2e4d` |
| 3 | Private WS ingestion wake + ingest-first reconcile | `8ab548c9` | `recovery-hlm-ws-private-ingestion-wake-verified-8ab548c9` |
| 4 | Immediate initial LONG TP operator amend | `708fbad5` | `recovery-hlm-initial-long-tp-operator-amend-verified-708fbad5` |
| 5 | Native amend overlay rebound guard | `f1be531c` | `recovery-hlm-native-amend-overlay-rebound-verified-f1be531c` |
| 6 | Cooperative yield unified compatibility (operator lock handoff) | `8f82131f` | `recovery-hlm-cooperative-yield-unified-compatibility-verified-a5c01503` (points at `8f82131f`) |
| 7 | Normal heartbeat READY flicker fix | `3e1b00d8` | `recovery-hlm-heartbeat-ready-flicker-verified-3e1b00d8` |
| 8 | Disarmed owned execution accounting recovery | `e45aed60` | `recovery-hlm-disarmed-accounting-recovery-verified-e45aed60` |
| 9 | External closure attribution + historical session retirement | *(pending commit)* | `recovery-hlm-external-closure-historical-retirement-verified-*` |

**Baseline:** `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` (frozen).

**Production at audit:** MainPID `779586`, disarmed, not restarted by this change.

## Runtime SHA256 (row 9 delta)

| File | SHA256 |
|------|--------|
| `dashboard/research_charts/hlm_worker_external_position_closure_v1.py` | `fa6a3c0d79eab721911b6a3b99f52a780d213c55cdb3b537a994db962e311cdc` |
| `dashboard/research_charts/hlm_historical_session_retirement_v1.py` | `0498c09b326e787d5cbdbb83f624732b18f67a4ca912951c64920db8e9308536` |
| `dashboard/research_charts/hlm_worker_execution_accounting_recovery_v1.py` | `a05704cca910f98c3ba2871577d05632e878bb6193993f298de000b841e1b88d` |
| `dashboard/research_charts/hlm_flat_accounting_recovery_v1.py` | `71b4dc48e4d93e0c318c289f421695ea09e6d99c22a2a077e4a63c461454ae99` |
| `dashboard/research_charts/hlm_live_flat_position_reconcile_v1.py` | `6678e612ad614689257dd7d2dd0ef7fb90986101e2e35099c7d1edf33b06690e` |
| `dashboard/research_charts/hlm_live_real_clean_start_v1.py` | `166dc45d7338240c650c258f75b398a779fd92123588516d3b4883399bf5a159` |
| `dashboard/research_charts/hlm_worker_engine_v1.py` | `879eee979f755f8b07ee3c2ea3a10b177fcc07bad69878fc2c22bb4c5345bf20` |