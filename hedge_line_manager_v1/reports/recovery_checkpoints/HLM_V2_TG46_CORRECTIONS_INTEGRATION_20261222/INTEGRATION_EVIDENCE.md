# HLM_V2_TG46_CORRECTIONS_INTEGRATION — evidence

**Status:** `HLM_V2_TG46_CORRECTIONS_INTEGRATION_DEV_VERIFIED`  
**DEV_VERIFIED tag:** `HLM_V2_TG46_CORRECTIONS_INTEGRATION_DEV_VERIFIED_20261222`  
**Mode:** CONTROLLED · DEV_ONLY · APPROVED_INTEGRATION  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-tg46-corrections-integration-dev`  
**Branch:** `feature/hlm-v2-tg46-corrections-integration`  

| Role | SHA |
|------|-----|
| Shared baseline | `8daafd485111e55d1edff2ce0b0400827e99d69f` |
| Cherry-pick integration HEAD | `79ac89bc01215c5a3575fdaddb244795a072e190` |
| Pre-finalization tip (docs) | `c1ac39aa8a87e9bda8419801073237bbb3613aae` |
| DEV_VERIFIED candidate | `6c51d46b996f4ae8e4944b826b6a2ec8f9875e21` (functional); tag on tip |

**Pre-integration tag:** `recovery-pre-hlm-v2-tg46-corrections-integration-20261222T1732Z` → `8daafd48`  
**Pre-finalization tag:** `recovery-pre-hlm-v2-tg46-corrections-integration-dev-verified-finalization-20261222T1800Z` → `c1ac39aa`

## Source packages (remote DEV_VERIFIED tags verified)

| Package | DEV_VERIFIED tag | `^{commit}` | Cherry-pick on integration |
|---------|------------------|-------------|----------------------------|
| Hedge open order qty display | `HLM_V2_HEDGE_OPEN_ORDER_QUANTITY_DISPLAY_FIX_DEV_VERIFIED_20261222` | `4b973e07` | `72d97b81` |
| Symbol-based flat position release | `HLM_V2_SYMBOL_BASED_FLAT_POSITION_RELEASE_DEV_VERIFIED_20261222` | `08734878` | `6340a1f8` |
| Direct state push (entry) | `HLM_V2_DIRECT_STATE_PUSH_ENTRY_DEV_VERIFIED_20261222` | `9d08fea3` | `dc19e0f1` |
| Direct state push all confirmed events | `HLM_V2_DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS_DEV_VERIFIED_20261222` | `2f44c9dc` | `79ac89bc` |

## Post-integration corrections (same branch, DEV_VERIFIED)

| Fix | Evidence doc |
|-----|----------------|
| Terminal flat release SSE publish | `TERMINAL_FLAT_RELEASE_PUSH_FIX_QA_PENDING.md` |
| Canonical overlay ID on SSE create | `CANONICAL_OVERLAY_ID_FIX_QA_PENDING.md` |
| Stale trade generation apply guard | `STALE_TRADE_GENERATION_STATE_APPLY_FIX_QA_PENDING.md` |

Independent Backend, Frontend, and Reconnect/resync QA **PASSED** (operator).

## Integration method

Cherry-pick onto `8daafd48`: qty → flat release → entry push → all-events. **No merge conflicts.**

Finalization commit adds integration QA corrections (flat SSE, overlay IDs, stale TG guard) plus focused tests.

## Regression summary

Authoritative tables in `DEV_VERIFIED_FINALIZATION.md`. Highlights:

- **107+** targeted pytest cases **passed** (incl. 5 known composite skips)
- Node push-client, canonical overlay, stale TG, chart P1–P4, hedge-open qty — **PASS**
- Pool smoke **1 failed** (`test_aps_load_clears_stoch_overlays`) — baseline-identical
- Worker trade-gen reset test — **Bybit network guard failure** — baseline-identical

## Explicit pending

- Browser live-performance acceptance
- Merge to `hlm-v2`, production deploy, TG46 recovery, restart, exchange writes

## Recovery references

| Ref | SHA |
|-----|-----|
| Pre-integration | `8daafd48` |
| Integrated cherry-picks | `79ac89bc` |
| Pre-finalization | `c1ac39aa` |
| DEV_VERIFIED | tag `HLM_V2_TG46_CORRECTIONS_INTEGRATION_DEV_VERIFIED_20261222` |