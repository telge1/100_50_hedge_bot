# TG38 Q1/Q2 — worker chart ownership + UI1b skip_revision_accept

**Baseline:** `db5ad11d` (F1) · **Parent:** `93cf7558`

## Q1

`save_worker_preview_persist`: when `cand_rev <= disk_rev`, never merge `action_lines`, `order_plan`, or `chart_line_unified` from worker. Worker-owned keys (`strategy`, `readiness`, `sync_state`, `prepared_orders`, etc.) still merge. `cand_rev > disk_rev` writes full worker doc unchanged.

## Q2

`renderLivePreviewState` with `skip_revision_accept: true` never calls `applyAcceptedLivePreviewRevision`. Divergent `preview.revision` vs watermark blocks render (`presentation_revision_mismatch_watermark` / stale-below). Authorized advancement remains on `applyAcceptedLivePreviewRevision` paths (e.g. `refresh_live_preview_light` before skip render).

## Rollback

`recovery-pre-hlm-tg38-q1-q2-revision-ownership-20261221T120000Z` → `93cf7558`