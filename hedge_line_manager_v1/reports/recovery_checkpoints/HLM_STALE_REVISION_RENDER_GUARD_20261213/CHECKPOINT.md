# HLM stale revision render guard (2026-12-13)

**Functional scope:** `renderLivePreviewState` returns before any UI mutation when `applyAcceptedLivePreviewRevision` rejects (stale revision, discarded preview identity).

**Manifest:** `deploy_runtime.sha256` (2 static paths).

**Regression:** `dashboard/tests/test_hlm_render_live_preview_stale_revision_guard_v1.js`

**Cache token (HLM script only):** `hlm-stale-revision-render-guard-20261213`

**Candidate SHA:** `263e6f3b7cd26bbc97dd46ae2a6146080d003e62`

**Rollback:** restore bytes from `HLM_STALE_REVISION_RENDER_GUARD_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213/pre_deploy/runtime_backup/` or prior deploy tag `HLM_CLOSE_REST_DRAG_EPOCH_FIX_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213`.