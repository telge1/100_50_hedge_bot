# Workspace inventory (Phase 1a)

| Area | Location | Notes |
|------|----------|--------|
| Production / runtime HLM Python | `dashboard/research_charts/hlm_*.py` | Authoritative :3000 bytecode path (not moved in 1a) |
| V2 foundation | `src/hlm/` | New modular boundaries |
| Dashboard API | `dashboard/research_charts/api.py` | Route orchestration |
| Frontend chart | `dashboard/static/js/research/`, `templates/` | Non-authoritative UI |
| Unit/integration tests | `dashboard/research_charts/tests/test_hlm_*.py` | ~250 files |
| Architecture tests | `tests/hlm_v2/` | V2 contracts |
| Test harnesses | `dashboard/research_charts/scripts/hlm_*harness*` | Non-production |
| Tools / deploy | `hedge_line_manager_v1/tools/` | Preflight, E2E |
| Docs | `docs/hlm_v2/`, `AGENTS.md`, `DASHBOARD_RESTART.md` | |
| Checkpoints | `hedge_line_manager_v1/reports/recovery_checkpoints/` | Historical; do not delete |
| Runtime user_data | `dashboard/research_charts/user_data/` | Live TG25; untouched |
| Secrets | `.env`, systemd drop-ins (not in repo) | Excluded from workspace search |
| Clutter | `node_modules/`, `.integration_goto_nav_*`, `__pycache__` | Search excluded |

## Misplacement notes (no mass moves in 1a)

- HLM modules live under `dashboard/research_charts/` for historical Flask import paths — **migration phased**.
- V2 `src/hlm/` is the target home for extracted logic; bridges remain until imports are rewired.