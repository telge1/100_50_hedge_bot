# HLM_HEDGE_CANCEL_POSITION_CONFIRMATION_DEPLOYED_READY

**Status:** `HLM_HEDGE_CANCEL_POSITION_CONFIRMATION_DEPLOYED_READY`  
**Date:** 2026-12-06 (UTC)  
**Fix commits:** `d1430b9f`, `c561deab`  
**Tag:** `stable-hlm-hedge-cancel-position-confirmation-deployed-ready-20261206`

## Pre-deploy behaviour (confirmed)

| Rule | Verification |
|------|----------------|
| No hedge cancel on stale/unknown long | `resolve_long_position_for_hedge_tick` + `allow_hedge_open_cancel` gate in `process_p1hfg_tick` |
| Confirmed long flat → hedge cancel | `CONFIRMED_LONG_FLAT` + existing `execute_open_hedge_cancel_batch` |
| REST/WS mismatch | REST reconcile via executor + fail-closed `POSITION_*` states; no blind open |
| No new hedge open when long unknown | Early exit on `POSITION_READ_FAILED` / `POSITION_UNKNOWN` with `long_qty <= 0` |
| Native hedge amend | Unchanged; `110001` → `order_not_exists_or_terminal` |
| Invalid trigger ladder at START | `INVALID_HEDGE_TRIGGER_LADDER` in `compute_preview_blockers` |
| Partial TP / Close Rest / Re-Hedge | Gates unchanged (`HLM_PARTIAL_TP_NATIVE_AMEND`, `HLM_CLOSE_REST_*`, `HLM_REHEDGE_*`) |

## Regression — PASS

**228 passed**, 8 deselected — `recovery_checkpoints/HLM_HEDGE_CANCEL_POSITION_DEPLOY_20261206T1118Z/files/regression_full_bundle.txt`

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — flat, 0 orders, no active/UNKNOWN sessions.

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` |
| MainPID | **3046598 → 3064596** |
| Health | **200** |
| Worker / Private WS | online, authenticated (`monitor_post_hedge_cancel_position_deploy.txt`) |
| Cache busters | unchanged `hlm-final-preview-sync-v1` (no UI change) |

State + drawings: checkpoint `files/state_backup/` + SHA256.

## Monitoring

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh` — existing sections retained; added:

- Audit tail: `event_type=hedge_cancel_position_decision`
- Journal grep: position confirmation / cancel block reasons

**Audit fields** (`hlm_live_real_worker_bridge_v1` on cancel path): `position_confirmation_status`, `position_source`, `rest_norm_reason`, `allow_hedge_open_cancel`, `hedge_cancel_blocked`, `reconciliation_result`, `actual_exchange_writes`.

## Operator

Hard refresh optional (static unchanged). Next REAL cycle: grep audit for `hedge_cancel_position_decision` to see keep vs cancel rationale.

## Prior docs

- Root cause: `HLM_HEDGE_CANCEL_POSITION_CONFIRMATION_ROOT_CAUSE.md`
- Candidate: `HLM_HEDGE_CANCEL_POSITION_CONFIRMATION_FIXED_CANDIDATE_READY.md`
- Incident audit: `HLM_REAL_HEDGE_ORDER_DISAPPEARED_AFTER_DRAG_AUDITED.md`