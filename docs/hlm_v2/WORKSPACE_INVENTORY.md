# Workspace inventory (Phase 1a+ organization)

Canonical layout map: **[WORKSPACE_ORGANIZATION.md](WORKSPACE_ORGANIZATION.md)**.

| Area | Location | Explorer root (workspace file) |
|------|----------|--------------------------------|
| V2 modular source | `src/hlm/` | HLM V2 · src/hlm |
| Production / runtime HLM Python | `dashboard/research_charts/hlm_*.py` | Dashboard & HLM runtime |
| Dashboard API | `dashboard/research_charts/api.py` | Dashboard & HLM runtime |
| Frontend chart | `dashboard/static/`, `dashboard/templates/` | Dashboard & HLM runtime |
| Unit/integration tests | `dashboard/research_charts/tests/test_hlm_*.py` | Dashboard & HLM runtime |
| Architecture tests | `tests/hlm_v2/` | Tests |
| Shared order layer | `order_engine/` | Legacy runtime · order_engine |
| Root shared modules | `core/`, `models/` | Historical & unrelated (on disk; import-critical) |
| Tools / deploy | `hedge_line_manager_v1/tools/` | Tools |
| Docs | `docs/hlm_v2/`, `AGENTS.md` | Docs / Repo essentials |
| Hygiene / retirement policy | `docs/hlm_v2/CODE_HYGIENE.md`, `LEGACY_RETIREMENT_*.md`, `.cursor/rules/hlm-v2-code-hygiene.mdc` | Docs / `.cursor/rules` |
| V2 report index | `reports/hlm_v2/` | Reports |
| Checkpoints | `hedge_line_manager_v1/reports/recovery_checkpoints/` | HLM recovery checkpoints |
| Pool runtime (frozen) | `dashboard/pool_order_plan_v1/`, `research/pool_recovery_*` | Dashboard / Historical |
| Runtime user_data | `dashboard/research_charts/user_data/` | Excluded from search; untouched |
| Secrets | `.env`, systemd drop-ins | Not in repo |

## Misplacement notes (no mass moves until migration phase)

- HLM modules remain under `dashboard/research_charts/` for Flask `research_charts` import paths.
- `hedge_line_manager_v1/tools/` is still the physical tools path; workspace labels it **Tools**.
- Large research trees stay at `research/`, `results/` — visible under **Historical & unrelated** only.