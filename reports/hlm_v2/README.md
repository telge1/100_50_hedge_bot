# HLM V2 reports

| Kind | Location |
|------|----------|
| Immutable recovery checkpoints | `hedge_line_manager_v1/reports/recovery_checkpoints/` |
| Phase / verification write-ups | `docs/hlm_v2/` and checkpoint `CHECKPOINT.md` files |
| Workspace organization audit | `docs/hlm_v2/WORKSPACE_ORGANIZATION.md` |

Add new V2 verification summaries here as markdown; link to checkpoint SHA and test commands. Do not duplicate checkpoint JSON fixtures in this folder.

For each migration checkpoint, capture **before/after** hygiene metrics listed in [CODE_HYGIENE.md](../../docs/hlm_v2/CODE_HYGIENE.md#architecture-metrics-per-migration) (file counts, baseline JSON fields, regression pass/fail).