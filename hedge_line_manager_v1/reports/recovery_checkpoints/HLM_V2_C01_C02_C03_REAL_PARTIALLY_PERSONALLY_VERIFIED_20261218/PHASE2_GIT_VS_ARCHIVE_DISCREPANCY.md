# Phase 2 — Resolve `8d224e4d` vs 1038-file production payload discrepancy

**Date:** 2026-12-18 (UTC)  
**Commit under audit:** `8d224e4d3a6ccd623fab0c40d829f08d6d9d34e5`  
**Branch:** `recovery/hlm-v2-chart-personally-verified-20261218`  
**Frozen pre-C01 manifest:** `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z/manifests/source_post.sha256`

## Summary

Agent 2 and prior alignment work compared Git **`git show 8d224e4d:<repo-relative-path>`** for the **normal repository source tree** against the **1038-path production manifest**. That comparison is **expected to fail** for this recovery commit design.

The **embedded recovery archive** inside the same commit **does** byte-match the frozen 1038-file production payload. Earlier successful “1038 reconstruction” used **archive paths or local backup `source/`**, not the normal Git tree at commit root.

| Comparison target | Match | Diff | Missing | Notes |
|-------------------|------:|-----:|--------:|-------|
| Local backup `.../source/` vs frozen manifest | 1038 | 0 | 0 | Pre-C01 production bytes |
| Git `8d224e4d` **normal paths** vs frozen manifest | 992 | 42 | 4 | Not authoritative for runtime |
| Git `8d224e4d` **embedded archive** `.../recovery_runtime_20261218/source/` vs frozen manifest | 1038 | 0 | 0 | Authoritative Git payload |
| Current production vs frozen manifest | 1035 | 3 | 0 | C01–C03 only |

## Normal Git tree vs manifest (Agent 2 finding reproduced)

Method: for each of 1038 manifest paths, `git show 8d224e4d:<path>` SHA256 vs manifest expected hash.

**Missing at normal Git paths (4):**

- `dashboard/research_charts/hlm_live_close_rest_manual_drag_v1.py`
- `dashboard/research_charts/hlm_live_close_rest_projection_v1.py`
- `dashboard/research_charts/hlm_prepared_local_drawing_mutation_v1.py`
- `dashboard/research_charts/mc8a_btc_scope_v1.py`

**42 hash mismatches** at normal paths (sample): `dashboard/research_charts/api.py`, `hlm_hedge_execution_v1.py`, `hlm_hedge_service_v1.py`, multiple tests and scripts — typical of **canonical DEV-aligned tree** captured at parent lineage, not production-only byte export.

## Embedded recovery archive (actual archived payload)

Prefix:

`hedge_line_manager_v1/reports/recovery_archives/HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218/recovery_runtime_20261218/source/`

Method: `git show 8d224e4d:<prefix><manifest-relpath>` for all 1038 entries.

**Result:** 1038 match, 0 diff, 0 missing — identical to local backup `hlm-v2-chart-recovery-personally-verified-20261218T063716Z/source/`.

## Root cause (causal chain)

1. Recovery commit `8d224e4d` stores production bytes under **`recovery_archives/.../source/`**, not by rewriting the entire normal `dashboard/` and `src/hlm/` tree at repository root to match production.
2. Tools or agents that hash **`8d224e4d:dashboard/...`** measure the **integration-branch working tree** at that commit, which diverges from production for 46 manifest-scoped paths (42 diffs + 4 missing in DEV comparisons documented under the prior partial freeze).
3. Tools that hash **backup `source/`** or **embedded archive `source/`** measure the **intended recovery payload** and correctly report 1038/1038.

## Binding guidance

| Need | Use |
|------|-----|
| Pre-C01 production source | Local backup `hlm-v2-chart-recovery-personally-verified-20261218T063716Z` **or** Git embedded archive under `8d224e4d` |
| Current production (with C01–C03) | Local backup `hlm-v2-c01-c02-c03-real-partially-verified-20261218T121725Z` **or** manifest `deploy_runtime.sha256` in this checkpoint |
| **Do not use** | Normal-path `git checkout 8d224e4d` alone as production runtime restoration |

No historical commits, tags, or recovery archives were modified in this assignment.

## References

- `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_AGENT2_ARCHITECTURE_AUDIT_20261218/AUDIT_REPORT.md` (§8d224e4d disproven as normal-path byte copy)
- `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218/PRODUCTION_SOURCE_AUTHORITY.md`