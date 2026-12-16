# HLM V2 preview mutation lifecycle — DEV checkpoint (2026-12-16)

## Scope

Client-side ordered preview mutation tail (`enqueuePreviewMutation`) for LIVE preview revision authority. Eliminates overlapping drag/mutation stale rollbacks. Does not address unconfirmed first Partial TP persistence.

## Recovery references

| Role | Ref |
|------|-----|
| Pre-change tag | `recovery-pre-hlm-v2-preview-mutation-lifecycle-20261216T202739Z` → `a246d43c` |
| Post-change commit | `7a152dd1` |
| Post-change tag | `recovery-hlm-v2-preview-mutation-lifecycle-dev-20261216T203500Z` |
| Branch | `feature/hlm-modular-v2-v1` |
| JS fingerprints | `research_charts.js` `e583768f…`; `hlm_hedge_manager_v1.js` `1afd08b0…` |

## Files

- `dashboard/static/js/research/hlm_hedge_manager_v1.js`
- `dashboard/static/js/research/research_charts.js`
- `dashboard/static/js/research/tests/hlm_preview_mutation_lifecycle_v1.test.js`

## Verified (DEV / Node VM)

- Sequential mutation tail with revision read at dispatch and accept before next job
- Identity / discarded-preview / setup epoch gate
- RESET ordering after prior accept; old snapshot blocked after invalidate
- Stale recovery accept path; presentation safe gate for `skip_revision_accept`
- Nested enqueue guard

## Not verified

- Browser operator acceptance
- Production deployment
- External `live/preview/update` callers (none in dashboard JS)

## Rollback

Checkout pre-change tag on V2 branch; no backend changes.