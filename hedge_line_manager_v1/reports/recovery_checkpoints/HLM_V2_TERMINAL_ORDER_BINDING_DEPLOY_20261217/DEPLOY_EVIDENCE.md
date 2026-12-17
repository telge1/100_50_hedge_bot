# HLM V2 terminal order chart binding — DISARMED production deploy evidence

**UTC:** 2026-12-17T14:33Z (local orchestration)  
**Classification:** `DISARMED` — operator personal chart / RESET acceptance **pending**

## Candidate

| Field | Value |
|-------|--------|
| Commit | `f3f0b9ca7089e8824dff8f63bb0a5d9a52f34fec` |
| Branch | `recovery/hlm-v2-cr-rh-coord-correction-20261217` |
| Dev tag | `recovery-post-hlm-v2-terminal-order-chart-binding-20261217T1715Z` |

## Pre-deploy state (verified)

| Check | Result |
|-------|--------|
| Exchange flat (DOGEUSDT scoped) | long 0, short 0, orders 0 |
| `real_session_active` (baee881d-live disk) | **false** |
| Pre-deploy MainPID env | **REAL armed** (`HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`) |
| CR/RH seven-file manifest on disk | **7/7 PASS** (pre-lifecycle `f270f98…`) |

## DISARM (before byte swap)

1. Disabled `zzzz-hlm-v2-real-activation.conf` → `…disabled_20261217T1433Z_terminal_binding_deploy`
2. Enabled `zz-hlm-unified-controlled-deploy-disarm.conf` (from `…disabled_real_arm`)
3. `systemctl --user daemon-reload` + `restart dashboard.service`
4. `preflight_ok_disarmed` **true**, exchange flat **true**

## Deploy actions

1. Backup → `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/backups/hlm-v2-terminal-order-chart-binding-predeploy-20261217T1433Z`
2. `systemctl --user stop dashboard.service`
3. Installed three candidate files (`sha256sum -c` candidate manifest **3/3 OK**)
4. `systemctl --user start dashboard.service`

## Post-deploy verification

| Check | Result |
|-------|--------|
| `/api/health` | **200** |
| MainPID (post) | **3194746** |
| `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` | **0** / **0** |
| Three-file SHA256 on disk | **3/3 PASS** (`deploy_runtime_three_candidate.sha256`) |
| GOLDEN six SHA256 | **6/6 PASS** (unchanged vs baseline doc) |
| CR/RH seven (post-terminal) | **7/7 PASS** (`deploy_runtime_seven_post_terminal.sha256`) |
| Port **3001** listener | **unchanged** (pid **1554351**) |
| `preflight_ok_disarmed` (post) | **true** |

## TG5 historical binding recovery (DISARMED)

**Mechanism:** `release_stale_real_hedge_drawings_for_preview` after `build_action_lines_from_chart` (hedge_setup `hlm-dogeusdt-baee881d`), flat snapshot, readonly **order history** terminal proof (`Filled` / `Deactivated`), then chart demote + lifecycle clear via deployed `f3f0b9ca` integration.

| Drawing | Order ID | Exchange terminal (readonly history) | Post recovery |
|---------|----------|--------------------------------------|---------------|
| `d-b87440d7fe44` | `d9ff5429-…` | **Filled** | `HLM_SIM` / `DRAFT`, no `hlm_exchange_order_id` |
| `d-4723a3e9af2b` | `08802474-…` | **Deactivated** (CancelByUser) | `HLM_SIM` / `DRAFT`, no `hlm_exchange_order_id` |

Session: `rehedge_order_id` **cleared**, `rehedge_state` **null**. `actual_exchange_writes`: **0**.

**Operational note:** One-shot recovery subprocess used `HLM_PRIVATE_READ_ENABLED=0` so `_readonly_history_order_manager` falls back to `load_canonical_order_manager` (order history capable). With `HLM_PRIVATE_READ_ENABLED=1`, `resolve_order_manager_for_accounting_recovery` returns execution-list-only OM and terminal history proof times out — same class of limitation documented for TG20 historical recovery (canonical OM for history reads). UI `live/real/state` path should be re-verified by operator under DISARMED poll.

## Operator pending (superseded for RESET / re-arm)

- ~~Personal RESET~~ — **accepted** 2026-12-17 (see `production_approval_operator_reset_acceptance_20261217.json`)
- REAL re-arm — **completed** 2026-12-17T14:46Z (`REAL_ARM_ACTIVATION_EVIDENCE.md`)
- **Pending:** operator personal **REAL START** only

## Rollback

```bash
PROD=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev
BACKUP=$PROD/dashboard/backups/hlm-v2-terminal-order-chart-binding-predeploy-20261217T1433Z
CKPT=.../HLM_V2_TERMINAL_ORDER_BINDING_DEPLOY_20261217
systemctl --user stop dashboard.service
(cd "$BACKUP" && sha256sum -c "$CKPT/manifests/deploy_runtime_three_predeploy.sha256")
for f in dashboard/research_charts/hlm_order_exchange_lifecycle_integration_v1.py \
         dashboard/research_charts/hlm_live_real_chart_order_adapter_v1.py \
         dashboard/research_charts/hlm_live_drawing_ownership_release_v1.py; do
  install -D "$BACKUP/$f" "$PROD/$f"
done
systemctl --user start dashboard.service
```

Restore REAL activation only with separate operator approval.