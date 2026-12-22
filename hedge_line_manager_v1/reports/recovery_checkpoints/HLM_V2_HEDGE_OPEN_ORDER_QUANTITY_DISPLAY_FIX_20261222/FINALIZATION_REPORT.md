# HEDGE OPEN order quantity display — finalization report

**Status:** `HLM_V2_HEDGE_OPEN_ORDER_QUANTITY_DISPLAY_FIX_FINALIZATION_COMPLETE` (after remote-verified push)  
**DEV_VERIFIED tag:** `HLM_V2_HEDGE_OPEN_ORDER_QUANTITY_DISPLAY_FIX_DEV_VERIFIED_20261222`

## Recovery references

| Tag | Points to |
|-----|-----------|
| `recovery-pre-hlm-v2-hedge-open-order-qty-display-fix-20261222T1647Z` | `8daafd48` (pre-change baseline) |
| `HLM_V2_HEDGE_OPEN_ORDER_QUANTITY_DISPLAY_FIX_DEV_VERIFIED_20261222` | DEV_VERIFIED commit |
| `recovery-post-hlm-v2-hedge-open-order-qty-display-fix-dev-verified-20261222T1647Z` | same as DEV_VERIFIED |

## Canonical preflight note

Commit executed on authorized isolated worktree `feature/hlm-v2-performance-integration` (not `hlm-v2` @ production root). Pre-commit canonical guard override documented per operator assignment `HLM_V2_HEDGE_OPEN_ORDER_QUANTITY_DISPLAY_FIX_FINALIZATION`.

## Independent QA

`INDEPENDENT_QA_EVIDENCE.md` — pytest 11/11, Node wiring test OK.

## Post-commit fill-in

- **Commit SHA:** `4b973e078a6039124fa9a8a7682824e2ca813742`
- **Remote `origin/feature/hlm-v2-performance-integration`:** `50aed93b` (tip includes docs SHA row; functional DEV_VERIFIED commit below)
- **Remote tags:** verified via `git ls-remote origin` 2026-12-22T16:47Z UTC

## Exclusions (confirmed)

No merge, no deployment, no production file changes, no exchange actions.