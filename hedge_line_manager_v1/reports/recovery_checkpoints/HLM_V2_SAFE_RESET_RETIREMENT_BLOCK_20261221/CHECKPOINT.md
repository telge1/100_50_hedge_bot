# Safe reset — respect blocked canonical session retirement

**Baseline:** `bfe8fccf`  
**Pre-change tag:** `recovery-pre-hlm-safe-reset-retirement-block-20261221T0910Z`

`_safe_reset_setup_impl` now raises `HlmHedgeValidationError` with `safe reset blocked: session:{reason}` when `_canonical_session_retirement_at_exchange_flat` returns `blocked: true`, before backup/purge.

Rollback: revert commit; reset to pre-change tag.