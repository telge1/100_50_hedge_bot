# Production :3000 runtime reconciliation — TG50 mixed state (read-only audit)

**Mode:** READ_ONLY · No restart · No deploy · No re-arm  
**Audit UTC:** 2026-12-23  
**MainPID (at audit):** `1874381` · `dashboard.service` active · `/api/health` 200

## Finding (Independent QA confirmed)

Production **already serves TG50 candidate JavaScript** from the production worktree tree, while the **last DISARMED combined deploy manifest** (2026-12-23) recorded **R1 `f35a099d`** bytes for the same paths. This is a **mixed runtime**: on-disk JS matches TG50 candidate; **in-process Python** for `hlm_execution_trace_obs_v1` may still reflect the pre-TG50 module loaded at last restart until a controlled redeploy/restart.

**No retrospective authorization** of the mixed state — document only, pending operator approval for DISARMED reconciliation deploy.

## Served bytes (`curl :3000`, read-only)

| Asset | Served SHA256 | R1 `f35a099d` SHA256 | TG50 candidate (disk) SHA256 |
|-------|---------------|----------------------|------------------------------|
| `research_charts.js` | `da5c1508…` | `df59d04c…` | `da5c1508…` (**match served**) |
| `hlm_hedge_manager_v1.js` | `baa6fd21…` | `6a0143b5…` | `baa6fd21…` (**match served**) |

## On-disk Python (production cwd tree)

| File | On-disk SHA256 | R1 deploy manifest SHA256 | TG50 candidate SHA256 |
|------|----------------|---------------------------|------------------------|
| `hlm_execution_trace_obs_v1.py` | `0a48bb43…` | `6813ec12…` (combined DISARMED deploy) | `0a48bb43…` (**disk already TG50**) |

**Interpretation:** Filesystem under `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` holds TG50 obs + JS; running interpreter may still use **6813ec12…** module image until restart. Recovery planning must assume **actual served JS = TG50** and **obs effective = verify after restart or import hook**.

## Combined runtime supplement

See `deploy_combined_runtime_supplement.sha256` — extends `HLM_V2_COMBINED_PRODUCTION_RUNTIME_SUPPLEMENT_512996cc_20261223` with TG50 candidate row + served-byte row + R1 reference row.

## DISARMED deployment plan (prepared, not executed)

1. Operator maintenance window; exchange flat; session inactive (unchanged).  
2. Recovery tag on **current served + on-disk** bytes (including mixed JS/OBS).  
3. Byte deploy **single coherent set**: either full R1 rollback **or** full TG50 trio + prior supplements — **operator choice**; this DEV_VERIFIED commit authorizes **Git** only, not production activation.  
4. `systemctl --user restart dashboard.service` only after explicit approval (`DASHBOARD_RESTART.md`).  
5. Post-restart: verify MainPID, served SHA256, `import` hash or file SHA for obs, health 200, REAL still disarmed.

**Status:** `PRODUCTION_RUNTIME_RECONCILIATION_READY_FOR_APPROVAL`