# HLM V2 ownership correction — mixed DISARMED production deploy evidence

**UTC:** 2026-12-17T10:17:12Z  
**Classification:** `OPERATOR_TEST_PENDING` (personal DISARMED chart acceptance not performed by Cursor)

## Authorization

| Field | Value |
|-------|--------|
| Functional candidate | `b935c510d08abda68e96502cb530d5087a410a6a` |
| Deployment tooling commit | `32bfe0e543f98c681841aa13748e1430ec4ab405` |
| Scope / allowlist | `v2_mixed_byte_deploy` / `MODULAR_V2_MIXED_BYTE_DEPLOY_v1` |
| Classification | `DISARMED_CHART_ONLY` |
| Approval file | `production_approval_operator_20261217.json` |

## Pre-deploy verification

| Check | Result |
|-------|--------|
| `test_edd9c8ec_candidate_js_bytes_unchanged` | **Outdated assertion** — compares `HEAD` JS to `edd9c8ec`; intentional delta `edd9c8ec..b935c510` for ownership correction |
| Candidate Git objects vs `deploy_runtime.sha256` | **PASS** (Python + JS); template staged from production + cache token (not `git show`) |
| Production predeploy manifest | **PASS** (`sha256sum -c` from production root) |
| Legacy gates 111/62/49 | **PASS** (`HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS`) |
| Mixed preflight pre | **PASS** |
| `preflight_ok_disarmed` | **true**; sole strict gate failure: `no_execution_fault` (sticky fault — approved DISARMED exception) |

## Deploy actions

| Item | Value |
|------|--------|
| Production root | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Backup | `dashboard/backups/hlm-v2-ownership-correction-mixed-predeploy-20261217T101712Z` |
| Files deployed | 6 (manifest `03716a82…`) |
| Restart | `systemctl --user restart dashboard.service` |
| MainPID (post) | `3086005` |
| Health | `GET /api/health` → **200** |

## Post-deploy verification

| Check | Result |
|-------|--------|
| Production filesystem vs `deploy_runtime.sha256` | **PASS** (6/6) |
| `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` on MainPID | **0** / **0** |
| Served JS `?v=hlm-v2-read-mutation-presentation-ownership-20261217` | **PASS** — `research_charts.js` `42b4ef43…`, `hlm_hedge_manager_v1.js` `9bd40d1a…` |
| Runtime template cache tokens | **PASS** (on-disk `research_charts.html`) |
| `preflight_ok_disarmed` (post) | **true** |
| `last_execution_fault` | **Unchanged** — `2026-12-14T18:26:01Z` / `AttributeError` (`list_iterator.throw`) |
| Canonical post preflight | **BLOCKED** only on `SERVED_HTML` token check against `http://127.0.0.1:3000/` (not research page; `/live-charts/research` requires auth). Filesystem manifest + served JS checks **PASS**. |

## Rollback

Restore six files from backup directory; verify `deploy_runtime_predeploy.sha256`; restart `dashboard.service`; re-verify health and DISARMED env.