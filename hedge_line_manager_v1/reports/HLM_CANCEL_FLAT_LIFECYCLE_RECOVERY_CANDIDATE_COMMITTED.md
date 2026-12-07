# HLM_CANCEL_FLAT_LIFECYCLE_RECOVERY_CANDIDATE_COMMITTED

**Prior audit:** `338ecc02` · `HLM_CANCEL_FLAT_RECONCILIATION_DEPENDENCY_AUDITED`  
**Supersedes deploy candidate:** `6cc5bd75` (logical cancel↔flat deadlock)  
**Production ref:** `8b932585` · **Branch:** `feature/ema-touch-structure-v2`

## Functional change (minimal)

1. **Decouple** hedge cancel authorization from `ENTRY_POSITION_FLAT_RECONCILED`.
2. **`exchange_corroborates_long_flat_for_hedge_cancel`**: REST long 0 + fail-closed bundle; second source via **worker probe zero** or **order-book pattern** (entry not open, owned opening hedge still on book). Single REST+accounting zero after fill **without** corroboration → block (g26/g29).
3. **`execute_open_hedge_cancel_batch`**: `allow_exchange_writes` requires valid `position_assess` with `allow_hedge_open_cancel` ( `None` → `hedge_cancel_blocked_missing_position_assess` ).
4. **`resolve_long_position_for_hedge_tick`**: optional open-order book inputs for corroboration (no extra REST on long>0 fast path).

`ENTRY_POSITION_FLAT_RECONCILED` / `assess_flat_release_eligibility` **unchanged** for session release.

## Integration tests (new)

`test_hlm_hedge_cancel_flat_lifecycle_integration_v1.py`: A–E worker-chain cases (no artificial `FLAT_RECONCILED` preset for cancel authorize).

## Regression

**261 passed**, 13 deselected (`hlm_run_regression_bundle.sh`).  
Checkpoint: `recovery_checkpoints/HLM_CANCEL_FLAT_LIFECYCLE_RECOVERY_COMMIT/`

## Remote commit

| Field | Value |
|-------|--------|
| SHA | `9f1345ac` (`9f1345ac79ae77ee8e8fe9ca73ce954e601e5760`) |
| Remote verify | `git ls-remote origin feature/ema-touch-structure-v2` → `9f1345ac…` |