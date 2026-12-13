# HLM Direct Line Commit — personally verified baseline (2026-12-13)

## Binding freeze status

**`HLM_DIRECT_LINE_COMMIT_PERSONALLY_VERIFIED_20261213`**

**Immutable functional candidate (frozen — do not retag):** `e6e32f6ee31651f9710e9990316299bdabe7f054`

**Scope:** Prepared-local line mutation, direct commit persistence, and post-reload price/quantity restoration on production :3000 — **not** active REAL execution.

## Preserved unrelated baselines (unchanged)

| Role | Ref |
|------|-----|
| REAL functional baseline (frozen) | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` |
| Pool runtime freeze | `stable-pool-runtime-browser-verified-20261202` |

## Production runtime at personal verify

| Field | Value |
|-------|--------|
| Functional bytes (authoritative) | `e6e32f6ee31651f9710e9990316299bdabe7f054` |
| Prior P1/P1B byte-deploy | `71ad32aa2ac12f2ac6ac2b2b78c75ba6b8dee2b1` (10 modules; 7 unchanged on disk at verify) |
| P1C+P1D cumulative deploy | `HLM_DIRECT_LINE_COMMIT_P1D_PRODUCTION_DEPLOY_DISARMED_20261213` |
| Production MainPID (post P1D deploy) | **1145798** |
| Frontend (unchanged) | `56aedc90ea68423208ef0d7d3ae2ddd48407ae97` |

### Runtime SHA256 manifests

| Manifest | Content |
|----------|---------|
| `deploy_runtime_cumulative.sha256` | P1C+P1D delta surface (3 modules @ `e6e32f6e`) |
| `deploy_runtime_production_lineage.sha256` | Full on-disk Python lineage at personal verify (10 P1 paths + `hlm_live_sync_coordinator_v1.py`) |

On-disk backups: `production_runtime_backup/` (representative modules).

## Personal operator verification

Evidence: `evidence/personal_browser_verification_operator_20261213.json`

Operator confirmed (browser, DOGE, prepared-local):

- Repeated drag on all three HLM lines without unexpected price changes or sibling overwrites.
- Ctrl+R reload; chart prices preserved; panel restored committed prices.
- Entry qty **500**; hedge qty **250 / 125 / 125**.
- Pool UI operational (**936** pools).

Verified configured trigger prices (exchange):

| Line | Price |
|------|-------|
| Hedge Open | **0.04795** |
| Partial TP (close 25) | **0.04786** |
| Re-Hedge | **0.04773** |

## Automated regression (pre-freeze)

`evidence/focused_tests_31_pass.txt` — **31 passed** (Direct Line Commit P1/P1B/P1C + placeability + drawing integrity).

## Architecture and price ownership invariants

1. **Configured trigger authority:** Persisted preview JSON is the exclusive configured trigger-price authority for prepared-local lines (`prepared_local_configured_price_authority_active`).
2. **Direct commit path:** Prepared-local drag persists under `serialized_setup` with `save_preview(..., expected_revision=)` before optional chart projection (`hlm_live_preview_drag_v1.py`).
3. **Sync/finalize guards:** Chart rebind and finalize paths preserve committed prices when price authority is active (`hlm_live_preview_sync_v1.py`, `hlm_live_finalize_v1.py`).
4. **Background FULL validate:** Coordinator persists only under the same `serialized_setup` writer lock with revision CAS and safe diagnostic merge (`hlm_live_sync_coordinator_v1.py` P1C+P1D).
5. **Atomic persist:** `save_preview` uses temp file + `os.replace`; revision CAS with optional unchanged revision for coordinator diagnostics (`hlm_live_store_v1.py`).

## Canonical deployment reference

Deploy checkpoint: `HLM_DIRECT_LINE_COMMIT_P1D_PRODUCTION_DEPLOY_DISARMED_20261213/CHECKPOINT.md`

Byte-deploy guard evidence: `evidence/production_byte_deploy_preflight_pass.txt`

Production restart (only): `systemctl --user restart dashboard.service` — see repo `DASHBOARD_RESTART.md`.

Regression before any future Direct Line Commit production byte-deploy:

```bash
./hedge_line_manager_v1/tools/hlm_canonical_production_byte_deploy_preflight_v1.sh \
  --candidate-sha e6e32f6ee31651f9710e9990316299bdabe7f054 \
  --authorized-sha e6e32f6ee31651f9710e9990316299bdabe7f054 \
  --checkpoint hedge_line_manager_v1/reports/recovery_checkpoints/HLM_DIRECT_LINE_COMMIT_PERSONALLY_VERIFIED_20261213/CHECKPOINT.md \
  --manifest-sha256 hedge_line_manager_v1/reports/recovery_checkpoints/HLM_DIRECT_LINE_COMMIT_PERSONALLY_VERIFIED_20261213/deploy_runtime_cumulative.sha256
```

## Recovery procedure

1. Confirm exchange flat and DISARMED flags before any runtime restore.
2. Restore bytes from `production_runtime_backup/` and/or `git show e6e32f6e:<path>` for cumulative 3 modules; full P1 surface from `71ad32aa` tree for remaining modules per `deploy_runtime_production_lineage.sha256`.
3. Verify manifests against production disk; restart via systemd only.
4. Re-run focused Direct Line Commit tests (31) on candidate before re-arming any deploy.

## Known limitations and separate observations (not fixed here)

Documented only — **out of scope** for this freeze:

- Delayed HLM panel initialization after browser reload.
- Close Rest percentage displayed **-0.3** after reload (operator observed change from **0.5**).
- Pre-existing HTTP **429** and pool-loading latency observations.
- Personal verify does not extend REAL START, worker execution, or mock/Playwright harnesses.

## Lineage tags (reference)

| Tag | Role |
|-----|------|
| `HLM_DIRECT_LINE_COMMIT_P1D_DEV_VERIFIED_20261213` | Dev candidate `e6e32f6e` |
| `HLM_DIRECT_LINE_COMMIT_P1D_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | DISARMED deploy authorization |
| **`HLM_DIRECT_LINE_COMMIT_PERSONALLY_VERIFIED_20261213`** | **This personal verify freeze** |