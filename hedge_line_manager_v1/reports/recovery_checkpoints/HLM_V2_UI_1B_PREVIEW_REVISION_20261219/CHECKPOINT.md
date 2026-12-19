# HLM V2 UI-1B — Preview revision consistency (2026-12-19)

## Baseline

- Pre-change: `recovery-pre-hlm-ui-1b-preview-revision-20261219T1245Z` → `3f73e8bc`
- UI-1C parent: `recovery-hlm-ui-1c-initial-long-tp-chart-20261219T1220Z` → `de4b3892`

## Changes

| File | Summary |
|------|---------|
| `hlm_hedge_manager_v1.js` | Validate via `enqueuePreviewMutation` + `renderAccepted`; skip-render blocked when preview.revision ≠ watermark |
| `research_charts.js` | Watermark-based drag payload revision; authority_recovered ≠ success; remove duplicate post-drag skip render |
| `hlm_ui_1b_preview_revision_mutation_harness_v1.mjs` | Node harness (consecutive drags, validate serialization, stale guard, light poll) |
| `test_hlm_prepared_drawing_preview_lifecycle_sync_v1.py` | Post-flat prepared drag contract (persisted preview, `live_update` scalar qty) |

Light polling remains outside mutation queue (revision-neutral server path).

## Tests (2026-12-19)

- `hlm_ui_1b_preview_revision_mutation_harness_v1.mjs` → `UI1B_preview_revision_harness_pass`
- pytest: UI-1B (static + harness subprocess), stale revision, prepared lifecycle (2), UI-1C (7), UI-1A (6) — **16+8 pass**
- No production deploy / restart / exchange writes

## Rollback

Revert UI-1B commit; tag `recovery-pre-hlm-ui-1b-preview-revision-*` on prior HEAD.