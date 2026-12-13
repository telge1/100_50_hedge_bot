# HLM Direct Line Commit P1D — DISARMED production deploy (2026-12-13)

**Limited status:** `HLM_DIRECT_LINE_COMMIT_P1D_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Immutable candidate:** `e6e32f6ee31651f9710e9990316299bdabe7f054`

**Recovery tag:** `HLM_DIRECT_LINE_COMMIT_P1D_DEV_VERIFIED_20261213`

| Role | Ref |
|------|-----|
| Prior production backend (on disk pre) | `71ad32aa2ac12f2ac6ac2b2b78c75ba6b8dee2b1` (P1/P1B ten-module deploy; **P1C never deployed**) |
| Frontend (unchanged) | `56aedc90ea68423208ef0d7d3ae2ddd48407ae97` |
| Development checkpoint | `HLM_DIRECT_LINE_COMMIT_P1D_20261213/CHECKPOINT.md` |

| MainPID | Role |
|---------|------|
| Pre | **1141055** |
| Post | **1145798** |

## Cumulative runtime (3 Python modules)

Manifest: `deploy_runtime_production.sha256` (from `HLM_DIRECT_LINE_COMMIT_P1D_20261213/deploy_runtime_cumulative.sha256`)

- `hlm_live_store_v1.py` — revision CAS + `allow_unchanged_revision`
- `hlm_live_preview_sync_v1.py` — diagnostic merge (no configured price restore)
- `hlm_live_sync_coordinator_v1.py` — `_persist_after_full_validate` under `serialized_setup`

## Mandatory gates (pre-deploy)

`pre_deploy/evidence/mandatory_gates_audit.txt` — **PASS**

- Shared writer lock: `serialized_setup` wraps reload → epoch/identity → CAS → `os.replace`
- RESET epoch + setup identity validated inside lock
- Candidate SHA256 verified vs `git show e6e32f6e`
- `pre_deploy_safety.json` — `mandatory_gate_ok: true`

## Deployment guard

`post_deploy/evidence/byte_deploy_preflight_production.txt` — must be **PASS**

## Pool / state

`pool_integrity_diff.txt` empty. `preview_ledger_reset_diff.txt` empty.

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-direct-line-commit-p1d-production-deploy-disarmed-20261213T1348Z` | Pre-byte-deploy backup (`pre_deploy/runtime_backup/`) |
| `HLM_DIRECT_LINE_COMMIT_P1D_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | Post-deploy DISARMED personal browser test (limited) |

## Limitations

Personal browser verification only. Not REAL authorization. No Playwright evidence.