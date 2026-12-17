# Deploy evidence — TG5 trade retirement five-file DISARMED deploy

**UTC:** 2026-12-17T15:25Z (local orchestration)  
**Reported status:** `HLM_V2_TG5_TRADE_RETIREMENT_DEPLOYED_DISARMED_OPERATOR_TEST_PENDING`

## Pre-deploy (read-only)

| Check | Result |
|-------|--------|
| Exchange DOGEUSDT positions | long **0**, short **0** (`fetch_positions`) |
| Open orders | **0** |
| Pre-deploy TG5 session (`hlm-dogeusdt-baee881d-live`) | TG **5**, `ENTRY_POSITION_FLAT_RECONCILED`, **stale** `confirmed_position_snapshot` **500 / 125** |
| MainPID env (pre) | `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1` (REAL re-armed post CR/RH) |

Evidence preserved: `evidence_preservation/post_rearm_20261217T1525Z_tg5_trade_retirement_deploy/`

## Operational DISARM (pre file install)

| Action | Result |
|--------|--------|
| Disable `zzzz-hlm-v2-real-activation.conf` | → `…disabled_20261217T1525Z_tg5_trade_retirement_deploy` |
| Enable `zz-hlm-unified-controlled-deploy-disarm.conf` | from `disabled_real_arm` |
| `systemctl --user restart dashboard.service` | **active**, MainPID **3219344** |
| MainPID env | `HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`, `HLM_AUTONOMOUS_OBSERVE_ONLY=1` |
| `/api/health` | **200** |

## Byte deploy (five files)

| Step | Result |
|------|--------|
| Backup | `dashboard/backups/hlm-v2-tg5-trade-retirement-five-predeploy-20261217T1525Z_tg5_trade_retirement_deploy` |
| Pre manifest `deploy_runtime_five_before.sha256` | **5/5 PASS** on production disk |
| `systemctl --user stop dashboard.service` | stopped |
| Install bytes from Git `9c002488` | five paths only |
| Candidate manifest `deploy_runtime_five_candidate_9c002488.sha256` | **5/5 PASS** |
| `systemctl --user start dashboard.service` | MainPID **3219467**, health **200**, DISARMED env verified |

## Post-deploy hash preservation

| Manifest set | Result |
|--------------|--------|
| GOLDEN six (`HLM_V2_OWNERSHIP_CORRECTION…/deploy_runtime.sha256`) | **6/6 PASS** |
| Terminal binding seven (`deploy_runtime_seven_post_terminal.sha256`) | **7/7 PASS** |
| Terminal binding three (`deploy_runtime_three_candidate.sha256`) | **3/3 PASS** |
| CR/RH seven **candidate** (`deploy_runtime_seven_candidate.sha256`) | **6/7** — `hlm_order_exchange_lifecycle_integration_v1.py` differs (superseded by later terminal-binding bytes; terminal seven manifest **PASS**) |
| Port **3001** listener | unchanged (separate PID **1554351**) |

## Canonical TG5 recovery (SAFE RESET, DISARMED)

| Action | Result |
|--------|--------|
| Active registry setup `hlm-dogeusdt-2447775c` SAFE RESET | `ok`, `actual_exchange_writes=0` |
| **Canonical** `live_setup_id=hlm-dogeusdt-baee881d-live` SAFE RESET (`confirm=true`) | `ok`, `actual_exchange_writes=0` |
| Post baee881d session | TG **5**, `ENTRY_POSITION_FLAT_RECONCILED`, **`confirmed_position_snapshot` absent**, `order_map` empty, `accounting_recovery_pending` **false** |
| `assess_automatic_clean_start_before_real_trade` | `ok=true`, `blocked=false` |
| Exchange (post) | flat **0/0**, orders **0** |

Archive: `user_data/hlm_safe_reset_archive_v1/DOGEUSDT_2026-12-17T152533Z` (registry setup) + baee881d retirement via `_canonical_session_retirement_at_exchange_flat` on second reset.

## Operator pending

- Personal DISARMED chart / clean-start acceptance on production `:3000`.
- **No REAL re-arm** or REAL START in this deploy.
- Worker ledger may still show historical **500/125** until next-entry worker sync; session gate reads **clean-start eligible** with zero exchange exposure.

## Rollback

See parent `CHECKPOINT.md` — restore five-file backup + systemd drop-ins from deploy backup dir; restart `dashboard.service`.