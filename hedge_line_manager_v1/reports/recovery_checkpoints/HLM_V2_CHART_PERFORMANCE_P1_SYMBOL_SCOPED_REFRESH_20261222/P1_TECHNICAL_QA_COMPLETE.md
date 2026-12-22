# P1 symbol-scoped overlay refresh — technical QA complete

**Status:** `P1_TECHNICAL_QA_COMPLETE_BROWSER_ACCEPTANCE_PENDING`  
**Canonical baseline (parent):** `deadae76` · `HLM_V2_TG44_PENDING_INTENT_AND_RECOVERY_STATUS_FIX_DEV_VERIFIED_20261222`  
**Development branch:** `feature/hlm-v2-chart-performance-refresh-dev` (not merged to `hlm-v2`)

## Technical QA (executed)

| Check | Result |
|-------|--------|
| `node dashboard/tests/test_hlm_chart_p1_symbol_scoped_refresh_v1.js` | **PASS** |
| TG44 adjacent pytest (44) | **PASS** |
| Classified baseline failures 1–5 vs `deadae76` | **identical** (non-blocking) |
| Pool / poll / `refreshOverlaysVisible` diff | **none** |

## Pending (not blocking technical QA)

| Item | Status |
|------|--------|
| Multi-pane browser acceptance (DOGE + foreign symbol) | **PENDING** |
| Liquidity pool overlay cadence / freshness in browser | **PENDING** |
| Production :3000 static activation | **NOT AUTHORIZED** |
| DEV_VERIFIED release tag on `hlm-v2` | **NOT APPLICABLE** (checkpoint branch only) |

## Recovery

- Pre-tag: `recovery-pre-hlm-v2-chart-performance-p1-checkpoint-20261222T1425Z` → `deadae76`
- Checkpoint tag: `recovery-hlm-v2-chart-performance-p1-checkpoint-20261222T1425Z` → P1 recovery commit