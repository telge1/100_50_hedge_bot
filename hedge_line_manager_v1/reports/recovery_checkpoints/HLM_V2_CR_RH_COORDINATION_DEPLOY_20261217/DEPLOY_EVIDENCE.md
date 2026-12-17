# Deploy evidence — CR/RH coordination seven-file DISARMED deploy

**UTC:** 2026-12-17T13:45Z  

## Pre-deploy

| Check | Result |
|-------|--------|
| Remote tag `recovery-post-hlm-v2-coordinator-cr-rh-align-20261217T1325Z` | `f05eb416` |
| Exchange flat (DOGEUSDT scoped) | long 0, short 0, orders 0 |
| Worker `last_execution_fault` | **None** (setup `hlm-dogeusdt-baee881d-live` fault null) |
| `evaluate_disarmed_operational_safety` (pre file swap) | **PASS** after DISARM + SAFE RESET |

## Deploy actions

1. Backup seven production files → `dashboard/backups/hlm-v2-cr-rh-coord-seven-predeploy-20261217T1345Z`
2. DISARM systemd (disable REAL activation, enable unified disarm)
3. `systemctl --user restart dashboard.service` — verify writes/armed **0**
4. SAFE RESET `DOGEUSDT` / `hlm-dogeusdt-baee881d-live` (`confirm=true`)
5. `systemctl --user stop dashboard.service`
6. Install staged candidate bytes (`staging_candidate_f05eb416/`) — `sha256sum -c` candidate manifest **7/7 OK**
7. `systemctl --user start dashboard.service`

## Post-deploy verification

| Check | Result |
|-------|--------|
| Production seven-file SHA256 | **7/7 PASS** vs `deploy_runtime_seven_candidate.sha256` |
| GOLDEN six SHA256 | **6/6 PASS** |
| `dashboard.service` | **active**, MainPID **3171887** = `:3000` listener |
| `/api/health` | **200** |
| MainPID `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` | **0** / **0** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** |
| `preflight_ok_disarmed` | **true** |
| Exchange flat | **true** |
| Module imports | production paths under `spread_recovery_hedge_short_dev` |

## Operator pending

Personal DISARMED chart check + separate REAL reactivation for Scenarios A/B (§6 operator acceptance scope).