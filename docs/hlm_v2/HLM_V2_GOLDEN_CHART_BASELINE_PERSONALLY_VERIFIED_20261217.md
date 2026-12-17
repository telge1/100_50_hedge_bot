# HLM V2 GOLDEN CHART BASELINE — personally verified (2026-12-17)

**Status:** `HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217` — **binding** functional chart reference for DISARMED production research charts.  
**Classification:** Personal DISARMED chart acceptance **PASS** (operator, 2026-12-17). REAL exchange execution **not** verified under this baseline.

> **Important:** Checking out the functional Git candidate alone does **not** reproduce the personally verified production runtime. Production is a **six-path mixed byte-deploy** with production-derived template cache tokens and unchanged surrounding `dashboard/research_charts/` modules, `src/hlm/`, pool paths, and systemd `PYTHONPATH`. Use the manifest, staged-artifact script, and backup provenance below.

---

## Immutable references

| Role | Ref |
|------|-----|
| **GOLDEN annotated tag (never move)** | `HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217` → **`b935c510d08abda68e96502cb530d5087a410a6a`** |
| Functional candidate | `b935c510d08abda68e96502cb530d5087a410a6a` |
| DEV verification tag | `HLM_V2_READ_MUTATION_PRESENTATION_OWNERSHIP_DEV_VERIFIED` → `b935c510` |
| Mixed deploy tooling commit | `32bfe0e543f98c681841aa13748e1430ec4ab405` |
| Production deploy evidence commit | `2096225e43d75332c057a4d225289c8e0eaface7` |
| Post-deploy operator-test tag | `HLM_V2_OWNERSHIP_CORRECTION_DEPLOYED_OPERATOR_TEST_PENDING` → `2096225e` |
| Deploy-ready tag (prep) | `HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL` → `32bfe0e5` |

---

## Production runtime

| Field | Value |
|-------|--------|
| Production runtime root | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Dashboard | `systemd --user` `dashboard.service`, port **:3000** |
| Cache token (both HLM host scripts) | `hlm-v2-read-mutation-presentation-ownership-20261217` |
| Pre-deploy backup (six files) | `dashboard/backups/hlm-v2-ownership-correction-mixed-predeploy-20261217T101712Z` |
| Checkpoint / manifests | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL/` |
| Candidate manifest file SHA256 | `03716a82cee27d12c5f0db057e82592c534a79bf6620379174d2ff6aca2e5661` |
| Mixed deploy policy | `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_MIXED_BYTE_DEPLOY_AUTHORITY_20261217/POLICY.md` |
| Deploy evidence | `…/DEPLOY_EVIDENCE_20261217T1017Z.md` |

### Six-file deployment manifest (authorized mixed runtime)

| Production path | SHA256 (verified on production after deploy) |
|-----------------|-----------------------------------------------|
| `dashboard/research_charts/hlm_live_service_v1.py` | `1e181a859430e32dd675750fd1c1daa63209c091ed3cbf1316f8d61445ec4c97` |
| `dashboard/research_charts/hlm_live_preview_sync_v1.py` | `72ff9f6c6bbe70c8dc674869d2680a14babd6df958e74e629a0addf0b794e149` |
| `dashboard/research_charts/hlm_live_setup_reset_state_v1.py` | `2dceac8de40dccc7c725a16b5a26e6a7feb7e342aca8db7077cf05f690904914` |
| `dashboard/static/js/research/hlm_hedge_manager_v1.js` | `9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44` |
| `dashboard/static/js/research/research_charts.js` | `42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94` |
| `dashboard/templates/research_charts.html` | `72ef70cc863fe6b77a5634f34d003e4ea9fdfe1dbb9cff0793e4ab4da5d6950f` |

Template staging rule: copy **live production** `research_charts.html`, change **only** the two HLM script `?v=` lines to the cache token above (see `stage_deploy_artifacts_from_candidate_v1.sh`).

### Dependency provenance (mixed runtime)

| Component | Source at deploy |
|-----------|------------------|
| Three Python modules above | Git `b935c510` objects (byte-deploy) |
| Two JS modules | Git `b935c510` objects (byte-deploy) |
| Template | Production baseline + cache token bump |
| `hlm.preview` / modular imports in `hlm_live_preview_sync_v1.py` | Production tree `src/hlm/` (unchanged; systemd `PYTHONPATH` includes production root) |
| All other `dashboard/research_charts/*.py` | Production integration bytes (unchanged by this deploy) |
| `stamp_setup_reset_epoch_on_preview` | Required; delivered via sixth file `hlm_live_setup_reset_state_v1.py` at candidate bytes |

Reproduce staged bytes:  
`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL/stage_deploy_artifacts_from_candidate_v1.sh`

---

## Canonical deploy and restart (reference only — not authorization to redeploy)

1. Materialize `deploy_artifacts/` (script above).
2. `HLM_PRIVATE_READ_ENABLED=1` — mixed preflight `--v2-mixed-byte-deploy --deploy-verify-phase pre` with operator approval JSON.
3. Backup six paths; verify `deploy_runtime_predeploy.sha256`.
4. Copy six staged files into production root paths.
5. **`systemctl --user restart dashboard.service`** (mandatory after Python bytes).
6. Verify health, MainPID env (`HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`), filesystem manifest, served JS hashes.
7. Post preflight `--deploy-verify-phase post` with `--served-base-url` (use authenticated `/live-charts/research` for HTML tokens — not `/`).

---

## Recovery and restoration

**Rollback to pre-ownership-correction production bytes:**

1. Restore all **six** files from `dashboard/backups/hlm-v2-ownership-correction-mixed-predeploy-20261217T101712Z`.
2. From production root: `sha256sum -c deploy_artifacts/deploy_runtime_predeploy.sha256` (checkpoint copy).
3. `systemctl --user restart dashboard.service`.
4. Verify `/api/health` 200, DISARMED env, and predeploy hashes on disk.

**Restore GOLDEN baseline** after a regression: redeploy using this document’s manifest (or staging script from `b935c510`), restart, re-verify hashes; personal chart acceptance required again after any byte change.

---

## Personally verified chart functionality (operator, 2026-12-17)

Symbol: **DOGEUSDT**, DISARMED production `:3000`.

| Behavior | Result |
|----------|--------|
| Fast RESET | PASS |
| Fast line definition | PASS |
| Fast line assignment | PASS |
| Individual line dragging | PASS |
| Repeated drag same line | PASS |
| Rapid consecutive drag different lines | PASS |
| No autonomous line price changes | PASS |
| Price persistence after browser reload | PASS |

**Verified prices (before and after reload):**

| Line | Price |
|------|-------|
| Hedge Open 50% | 0.04558 |
| Hedge TP 25% | 0.04538 |
| Re-Hedge 25% | 0.04508 |
| Close Rest 25% | 0.04594 |

---

## DEV and regression evidence (candidate `b935c510`)

| Suite | Result |
|-------|--------|
| `hlm_preview_mutation_lifecycle_v1.test.js` M01–M22 | 22/22 pass |
| `test_hlm_live_get_read_only_v1.py` | 6 pass |
| `tests/hlm_v2/` | 775 passed, 5 skipped |
| Legacy gates 111 + 62 + 49 | `HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS` |
| Mixed deploy preflight (pre/post deploy) | PASS (post HTML via `/` incomplete; see below) |

---

## Verification boundaries (honest)

| Item | Status |
|------|--------|
| Personal DISARMED chart acceptance | **PASS** (operator) |
| REAL exchange execution | **Not performed** |
| Historical `last_execution_fault` (2026-12-14) | **Unchanged** — not cleared |
| Singleton `_hlmDragLive` pending-slot limitation | **Not reproduced** during acceptance; documented in DEV checkpoint |
| HTTP **429** on `/api/research/pane` | Operator-observed; **no correction authorized** |
| Post-deploy canonical HTML probe via `/` | **Incomplete** (401/ wrong page) at deploy time |
| Authenticated research page HTML tokens (2026-12-17 doc freeze) | **PASS** — `GET /live-charts/research` with valid persisted session cookie: HTTP 200; both `research_charts.js?v=hlm-v2-read-mutation-presentation-ownership-20261217` and `hlm_hedge_manager_v1.js?v=…` present in rendered HTML |

---

## Baseline protection (policy)

This GOLDEN CHART BASELINE is the **authoritative functional reference** for future HLM V2 chart work.

Future chart changes must:

- Compare behavior and bytes against this baseline and manifest.
- Preserve all personally verified functionality unless the operator explicitly approves a documented exception.
- Obtain explicit operator approval before production chart deploy.
- Be independently verified (DEV tests + personal chart acceptance).
- Use a **new** recovery checkpoint and must **not** move or retag `HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217`.

Do **not** add new runtime guards or enforcement mechanisms solely to protect this baseline; rely on process, manifests, and Git immutability.

---

## Related checkpoints

- `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_READ_MUTATION_PRESENTATION_OWNERSHIP_DEV_VERIFIED/CHECKPOINT.md`
- `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL/CHECKPOINT.md`