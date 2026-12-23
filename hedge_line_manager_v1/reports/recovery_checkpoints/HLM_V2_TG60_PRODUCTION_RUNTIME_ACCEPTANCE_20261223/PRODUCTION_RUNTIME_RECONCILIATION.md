# HLM_V2_TG60 — production runtime reconciliation (operator acceptance)

**Status:** `TG60_PRODUCTION_RUNTIME_ACCEPTANCE_CHECKPOINT`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · DOCUMENTATION_ONLY · OPERATOR_APPROVED_PRODUCTION_ACCEPTANCE  
**Runtime authority:** `4b67057360e16967d636c7e86ed043ad4470ad0e`  
**DEV_VERIFIED tag:** `HLM_V2_LONG_TG60_CHART_STABILIZATION_DEV_VERIFIED_20261223` → `4b670573`  
**Prior authorized production deploy:** TG59 (`HLM_V2_TG59_PRODUCTION_DEPLOY_DISARMED_20261223`) — backend stack unchanged  
**UTC evidence window:** 2026-12-23T19:30:00Z (read-only verification)  
**SHORT:** untouched

## Unauthorized direct production edit (transparent record)

During TG60 **DEV_ONLY** implementation, `dashboard/static/js/research/hlm_hedge_manager_v1.js` was edited **in place** on the production source root (`/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`, listener **:3000**) **without** an operator-approved TG60 DISARM/byte-deploy checkpoint, recovery tag, or production deploy documentation.

That path violation is **not** retroactively approved as a deployment procedure. This checkpoint **documents observed runtime bytes** against DEV_VERIFIED commit **`4b670573`** and records **operator acceptance of the reconciled state** for audit continuity only.

**Future implementation:** functional changes must occur **only** in isolated DEV worktrees (`dev/hlm-v2-tg*-*` branches); production :3000 updates require explicit DISARM → manifest-verified byte-deploy → documented re-arm (same pattern as TG55–TG59).

## Correction to prior DEV_VERIFIED documentation

`HLM_V2_LONG_TG60_CHART_STABILIZATION_DEV_VERIFIED_20261223/01_TG60_FINAL_INDEPENDENT_DEV_VERIFIED.md` (initial commit) incorrectly stated that production :3000 still served **pre-TG60** JS (`5e304355…`). Read-only verification at finalization time already showed disk/HTTP at **`23744822…`** (TG60 candidate = `4b670573` archive). This reconciliation supersedes that production sentence.

## Verified runtime (read-only, no changes made in this assignment)

| Layer | Check | Result |
|-------|--------|--------|
| Disk `hlm_hedge_manager_v1.js` | SHA256 | `23744822f306a322a20077e25734bd1a40dfcdb097d2be2ed24a0b5c6c188bb1` |
| HTTP `:3000/static/js/research/hlm_hedge_manager_v1.js` | SHA256 | `23744822f306a322a20077e25734bd1a40dfcdb097d2be2ed24a0b5c6c188bb1` |
| HTTP ≡ disk | `cmp` | **match** |
| `git archive 4b670573` (manager JS) | SHA256 | **match** |
| Eight-file stack | `tg60_production_stack_compatibility.sha256` | **8/8 OK** on production disk |
| TG59 official JS hash (pre-TG60 deploy record) | `5e304355…` | **superseded on disk** by `23744822…` (not via TG60 deploy doc) |
| `/api/health` | :3000 | **200** |
| `dashboard.service` MainPID | | **4120461** (active since TG59 re-arm window 2026-12-23 ~19:31 CET) |

Sanitized machine evidence: `verified_runtime_20261223T193000Z.json`

## Explicitly not done / still pending

- No DISARM, restart, byte-deploy, or exchange writes in this assignment.
- **Personal browser / REAL trace acceptance** remains **PENDING** (≥5 min, no per-overlay price alternation).
- This checkpoint does **not** replace a formal `PRODUCTION_DEPLOY_DISARMED` recovery package for TG60.

## Rollback reference (authorized deploy path only)

Restore TG59 JS bytes: `5e30435563884d05e82ab33a6487ebdb42f91c8639d337922a26d815d8d2da97` from `HLM_V2_TG59_PRODUCTION_DEPLOY_DISARMED_20261223` pre-deploy backups or `git archive` at last TG59-documented production stack; re-verify `tg59_production_stack_compatibility.sha256`.