# HLM V2 preview mutation lifecycle — PM correction checkpoint (2026-12-17)

## Recovery references

| Role | Ref |
|------|-----|
| Preserved baseline | `7a152dd1` / `recovery-hlm-v2-preview-mutation-lifecycle-dev-20261216T203500Z` |
| Pre-correction tag | `recovery-pre-hlm-v2-preview-mutation-correction-20261217T080504Z` → `630d9e89` |
| Functional correction | `edd9c8ec` |
| Post-correction tag | `recovery-hlm-v2-preview-mutation-correction-dev-20261217T081200Z` → `edd9c8ec` |
| Branch | `feature/hlm-modular-v2-v1` |

## Correction summary

- Removed `_hlmPreviewMutationInnerDepth` / `nested_enqueue` rejection.
- Failed stale recovery: `invalidateLivePreviewClientState(symU, { clear_discarded_preview_id: true })` without `discarded_preview_id`.
- Single drag recovery path inside mutation job; acceptance-gated mutation results.
- Canonical sync: UI timeout decoupled from worker await; `refreshRealStateLight` after tail.
- Assign/clear identity captured before first async work.

## Verified (Node VM)

See `dashboard/static/js/research/tests/hlm_preview_mutation_lifecycle_v1.test.js` (M01–M08).