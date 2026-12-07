# HLM_AUTHORITATIVE_LONG_EXIT_CONFIRMATION_CANDIDATE_COMMITTED

**Prior audit:** `2ff20a27` · `HLM_LONG_FLAT_CORROBORATION_SAFETY_AUDITED` (accepted)  
**Supersedes deploy candidate:** `9f1345ac` (false order-book / worker-probe corroboration)  
**Production ref:** `8b932585` · **REAL baseline:** `1c16683a` · **REAL hedge:** `2d61be56`  
**Branch:** `feature/ema-touch-structure-v2`

## Functional change (minimal)

1. **Removed** false corroboration: order-book pattern (entry closed + hedge on book) and REST-derived worker-probe zero are **not** independent long-exit proof.
2. **`hlm_authoritative_long_exit_evidence_v1`**: Private execution WS ingest (Sell, `positionIdx` 1, generation + post-entry timing); session-persisted evidence; cancel-path **order history** fallback when WS missed; partial close does not authorize full exit.
3. **`exchange_corroborates_long_flat_for_hedge_cancel`**: REST long 0 + authoritative exit evidence + no conflicting position reads; `ENTRY_POSITION_FLAT_RECONCILED` still **not** required before cancel.
4. **Worker**: single WS parse fan-out to entry fills + long-exit accumulator (no parallel WS stack).
5. **Entry anchor**: `authoritative_entry_fill_evidence` recorded on confirmed entry WS match for temporal ordering.

No extra REST on accounting/fresh long `> 0` fast path. No timers. No exchange writes in tests.

## Regression matrix (A–H)

| Case | Module |
|------|--------|
| A g29 hedge on book, REST 0, no exit | `test_hlm_hedge_cancel_flat_lifecycle_integration_v1` |
| B true exit → cancel → flat reconcile | same |
| C partial long close | `test_hlm_authoritative_long_exit_evidence_v1` |
| D stale generation | same |
| E hedge Sell idx 2 | same |
| F missed WS + history | same |
| G restart + persisted evidence | same |
| H partial TP path | integration + recurrence (unchanged) |

Prior cancel tests updated: book-pattern cancel requires stamped exit evidence.

## Regression

**266 passed**, 13 deselected (`hlm_run_regression_bundle.sh`).  
Checkpoint: `recovery_checkpoints/HLM_AUTHORITATIVE_LONG_EXIT_CONFIRMATION_COMMIT/`

## Deployment

**NOT approved** — candidate only (`git push` + review). No production deploy, restart, or exchange writes.

## Remote commit

| Field | Value |
|-------|--------|
| Functional SHA | `e0c61405` (`e0c61405…`) |
| Remote verify | `git ls-remote origin feature/ema-touch-structure-v2` |