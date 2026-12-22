# HLM V2 — Authority + Performance P1 local integration

**Status:** `HLM_V2_INTEGRATION_DEV_VERIFIED`  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**  
**Not pushed** to `origin/hlm-v2` beyond authority commit — integration commits local only.

## Verified component SHAs

| Component | Commit | Remote |
|-----------|--------|--------|
| Overlay matching | `1ad594282a0a242207260e17973415da3e9e4255` | on `origin/hlm-v2` (ancestor) |
| Authority DEV_VERIFIED | `1cea2b92d6facd1876da4f487bca24d498dfd977` | **pushed** · tag `HLM_V2_INITIAL_TP_PRICE_AUTHORITY_FIX_DEV_VERIFIED_20261222` |
| Performance P1 functional | `d37f189e4b7b2338ec44e3b6b32ece6ee47963f9` | cherry-pick → `39818ca7` |
| Performance P1 evidence | `3cf0861f6d149348af23bd54f5cdb5ee60710e29` | cherry-pick → `e6848ed0` |

## Local integration HEAD

`e6848ed0f75c83f2facbb52f82b38e4c22b80bb2` (2 commits ahead of `origin/hlm-v2`; **not pushed**)

## Recovery refs

| Tag | Points to |
|-----|-----------|
| `recovery-pre-initial-tp-price-authority-fix-1ad59428-20261222T0905Z` | `1ad59428` (unchanged) |
| `recovery-post-initial-tp-price-authority-fix-20261222` | `1cea2b92` (remote) |
| `recovery-pre-authority-performance-p1-integration-20261222` | `1cea2b92` (local) |

## Integration method

- Cherry-pick `-x` of `d37f189e` then `3cf0861f` onto `1cea2b92` — **conflict-free**.
- Functional file diff vs isolated P1 branch: **byte-identical** for `hlm_hedge_manager_v1.js` and P5A cadence test.

## Regression

See `INTEGRATION_REGRESSION_RESULTS.md` (filled after Phase C).