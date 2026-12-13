# HLM Close Rest Trading Box + persistent line — DISARMED production deploy (2026-12-13)

**Limited status:** `HLM_CLOSE_REST_TRADING_BOX_PERSISTENT_LINE_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Immutable candidate:** `ebcc6592c9ed2f96486b082dcd5ca76e7da30f07`

**Development checkpoint:** `HLM_CLOSE_REST_TRADING_BOX_PERSISTENT_LINE_20261213/CHECKPOINT.md`

| Role | Ref |
|------|-----|
| Prior cumulative backend on disk (DLC P1D trio + older Close Rest bytes) | mixed — see `pre_deploy/evidence/runtime_pre.sha256` |
| Parent personally verified DLC baseline | `e6e32f6ee31651f9710e9990316299bdabe7f054` |

| MainPID | Role |
|---------|------|
| Pre | **1145798** |
| Post | **1164514** |

## Cumulative runtime (16 paths)

Manifest: `deploy_runtime_production.sha256` (from dev `deploy_runtime_cumulative.sha256`)

Python Close Rest Trading Box, entry preparation, panel, services, store/sync/preview trio; static `hlm_hedge_manager_v1.js`; `research_charts.html` cache-bust token `hlm-close-rest-trading-box-persistent-line-20261213`.

## Mandatory gates (pre-deploy)

`pre_deploy/evidence/mandatory_gates_audit.txt` — **PASS**

`pre_deploy/evidence/pre_deploy_safety.json` — `mandatory_gate_ok: true` (authenticated REST flat, zero orders, inactive real session, empty ledger fills, DISARMED execution, WS ready).

## Deployment guard

`post_deploy/evidence/byte_deploy_preflight_production.txt` — must be **PASS**

## Pool / state

`pool_integrity_diff.txt` empty. `preview_ledger_reset_diff.txt` empty.

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-close-rest-trading-box-persistent-line-production-deploy-disarmed-20261213T144220Z` | Pre-byte-deploy backup (`pre_deploy/runtime_backup/`) |
| `HLM_CLOSE_REST_TRADING_BOX_PERSISTENT_LINE_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | Post-deploy DISARMED personal browser test (limited) |

## Re-Hedge quantity logic

**Unchanged** — existing native qty amend after Close Rest fill remains as deployed (not in this manifest).

## Remaining REAL verification gaps

- Production browser: Trading Box `planned_long_qty` / `close_rest_offset_pct` START commit and panel **CLOSE REST 25%** card (DISARMED UI only).
- Persistent Close Rest line visibility after Partial TP (deferred draggable overlay).
- Manual Close Rest drag submit/amend on REAL (`hlm_live_close_rest_manual_drag_v1.py`) — not executed in this deploy scope.
- Full hedge cycle REAL: Partial TP → Re-Hedge 125 → Close Rest → Re-Hedge qty amend 125→250 (coordination pre-existing; not re-tested on this surface).

## Limitations

Personal browser verification only. Not REAL authorization. No automated browser evidence in this checkpoint.