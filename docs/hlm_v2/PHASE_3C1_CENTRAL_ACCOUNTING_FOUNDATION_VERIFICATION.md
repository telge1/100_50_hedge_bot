# Phase 3c.1 — Central Accounting Foundation

**Verdict:** `HLM_MODULAR_V2_PHASE3C1_CENTRAL_ACCOUNTING_FOUNDATION_DEV_VERIFIED`

**Branch:** `feature/hlm-modular-v2-v1`  
**Baseline reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`

## Reused logic

- Full replay body from frozen `hlm_setup_ledger_v1` → `hlm.accounting.ledger`
- Thin legacy bridge re-exports `HlmSetupFill` / `HlmAccountingState`
- Dynamic BE: `hlm.strategy.break_even` unchanged formulas; shared fee rate via `hlm.core.fee_policy`

## Baseline parity

- Simulated fills (`fee=None`): ledger + BE match legacy replay (cycle B step 6)
- Explicit exchange `fee` on fills: **documented divergence** — V2 uses conservative calculated `fees_paid` only ([FEE_POLICY.md](FEE_POLICY.md))

## Mirrored tests

Primary LONG cycle B, SHORT-primary hedge cycle, duplicate `execId`, funding, reconciliation dedup vs accounting `seen`, combined BE.

## Regression

V2 full suite + mandatory legacy gates (see commit message).

## Blockers

Production worker path, persistence cutover, SM/TM/charts — unchanged.