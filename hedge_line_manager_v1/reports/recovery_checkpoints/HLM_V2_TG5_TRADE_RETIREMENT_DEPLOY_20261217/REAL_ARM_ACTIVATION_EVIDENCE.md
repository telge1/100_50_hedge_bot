# HLM V2 TG5 trade retirement — REAL re-arm evidence

**UTC:** 2026-12-17T15:33Z  
**Status:** `HLM_V2_TG5_TRADE_RETIREMENT_REAL_ARMED_OPERATOR_TEST_PENDING`  
**Classification:** REAL systemd re-arm only — **operator REAL START not performed**

## Operator acceptance (recorded)

- Operator approves REAL re-arm after TG5 five-file DISARMED deploy.
- Functional candidate: `9c002488` | Deploy evidence commit: `f031293b`

## Protocol

| Item | Value |
|------|--------|
| Global Master Development Protocol | **V1.0.1** |
| HLM Master Operating Protocol | **V4** |
| Mode | **CONTROLLED** |

## Pre-rearm verification (read-only)

| Check | Result |
|-------|--------|
| Exchange DOGEUSDT | long **0**, short **0** |
| Open orders | **0** |
| Canonical TG5 session (`hlm-dogeusdt-baee881d-live`) | TG **5**, `ENTRY_POSITION_FLAT_RECONCILED`, **no** `confirmed_position_snapshot`, `accounting_recovery_pending` **false** |
| `assess_automatic_clean_start_before_real_trade` (baee881d + 2447775c, flat book) | `ok=true`, `blocked=false` |
| Historical worker ledger (baee881d, TG5) | **500 / 125** on disk |
| `reconcile_stale_worker_accounting_before_new_entry` (dry, flat, no executor) | `retired=true`, `reason=pre_entry_stale_ledger_retire`, `trade_generation=6` |
| Clean-start worker sync **before entry** (existing code) | `synchronize_worker_trade_generation_for_new_entry` runs in `execute_start` when `worker_sync_required`, **before** `obs_entry_dispatch` permit; `reconcile_stale_worker_accounting_before_new_entry` runs **before** entry POST when flat and `q0>0` |
| `preflight_ok` / `preflight_ok_disarmed` (pre-rearm snapshot) | **true** / **true** |
| `last_execution_fault` | **null** |
| Runtime manifests post TG5 deploy | Five **5/5**, GOLDEN six **6/6**, terminal seven **7/7**, terminal three **3/3** |

### Prepared chart action lines (operator START prerequisite)

| Item | Result |
|------|--------|
| Registry active setup | `hlm-dogeusdt-2447775c` → **0** SIM hedge hlines via `collect_sim_hlines` |
| Canonical live setup chart bindings | `hlm-dogeusdt-baee881d-live` → **3** assigned hlines: `hedge_open_50` (0.04638), `hedge_close_25` (0.04609), `re_hedge_50` (0.04578) |
| Fourth hedge line (`close_rest` / signed close rest) | **not** present on chart at re-arm time |
| Live preview on disk (`2447775c-live`) | **absent** (post SAFE RESET) |

**Note:** REAL START requires operator-aligned registry/setup, full hedge line set, and `live_prepare` sync — not executed here.

## REAL activation (systemd)

1. Disabled `zz-hlm-unified-controlled-deploy-disarm.conf` → `…disabled_20261217T1533Z_tg5_trade_retirement_rearm`
2. Enabled `zzzz-hlm-v2-real-activation.conf` (from `…disabled_20261217T1525Z_tg5_trade_retirement_deploy`)
3. `systemctl --user daemon-reload` + `restart dashboard.service`

## Post-rearm verification

| Check | Result |
|-------|--------|
| `/api/health` | **200** |
| MainPID (pre → post) | **3219467** → **3223269** |
| `HLM_LIVE_REAL_WRITES` | **1** |
| `HLM_LIVE_USER_REAL_ARMED` | **1** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **0** |
| `HLM_HEDGE_EXECUTION_ENABLED` | **1** |
| `HLM_CLOSE_REST_EXECUTION_ENABLED` | **1** |
| `HLM_REHEDGE_EXECUTION_ENABLED` | **1** |
| `HLM_TRADE_COORDINATOR_ENFORCEMENT` | **1** |
| `HLM_PRIVATE_READ_ENABLED` | **1** |
| Private WS `overall` (REAL-armed CLI gate) | **READY** (connected, authenticated, order/position/execution subscriptions) |
| Worker `observe_only` | **false** |
| Port **3001** | unchanged (pid **1554351**) |
| Runtime bytes | unchanged vs post-deploy manifests (five + GOLDEN + terminal seven/three) |

Raw capture: `evidence_preservation/pre_real_rearm_20261217T1533Z_tg5_trade_retirement/`

## Live monitoring (read-only)

- [monitor_post_real_rearm_20261217T1533Z.txt](./monitor_post_real_rearm_20261217T1533Z.txt) — `hlm_p1hfl_live_hedge_audit_monitor.sh` + `hlm_cols_v1_live_monitor.sh`
- No new `execution_fault` at activation time

## Operator pending

- Personal **REAL START** and live trade acceptance (not executed by automation)
- Complete fourth hedge line / registry alignment if required for your START plan
- Monitor journal/audit during first REAL cycle

## DISARM rollback (reference)

Re-enable `zz-hlm-unified-controlled-deploy-disarm.conf`; disable `zzzz-hlm-v2-real-activation.conf`; `daemon-reload`; `systemctl --user restart dashboard.service` (see terminal-binding REAL evidence precedent).