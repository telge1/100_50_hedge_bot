# Diagnostic evidence index (local only — not GitHub)

Runtime trading state is **not** part of the restorable source payload.

| Evidence | Path (production host) |
|----------|-------------------------|
| E2E execution trace | `dashboard/research_charts/user_data/hlm_execution_trace_v1/hlm_e2e_execution_trace.jsonl` |
| Pre–false-flat session backup | `dashboard/research_charts/user_data/hlm_live_real_exec_v1/backups/pre_flat_position_reconcile_DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json.20261218T090140Z` |
| Drawings (mutable) | `dashboard/research_charts/user_data/drawings.json` (mtime ~09:01:40Z incident) |
| Observability logs | `dashboard/research_charts/user_data/hlm_observability_v1/` |
| RCA report | `../HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218/HLM_V2_REAL_PARTIAL_TP_REHEDGE_DRAG_RCA_20261218.md` |
| Restoration analysis | `../HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218/HLM_V2_CHART_RESTORATION_PLAN_READ_ONLY_20261218.md` |

Copy diagnostic bundles only to operator-local backup paths (e.g. freeze `diagnostic_refs/`). Do not commit session files or traces containing account/order detail to GitHub.