# HLM V1 — REAL START stale Position Authority correction (2026-12-12)

## Production incident

- Runtime: `e985c39f` + `9613de27`
- Session: `hlm-dogeusdt-baee881d-live`, `trade_generation` **19**
- Embedded `position_authority.trade_generation` **18**, `long_state` `CONFIRMED_ACTIVE`, qty **500**
- Exchange: both legs flat, no orders, no writes
- Rejection: `clean_start_gate` → `position_authority_long_active`

## Root cause

1. `assess_automatic_clean_start_before_real_trade` evaluated flat eligibility from REST qty **without** ingesting REST into generation-scoped Position Authority (unlike `reconcile_flat_position_lifecycle_session`).
2. `_resolve_position_authority` returned embedded `session["position_authority"]` **without** requiring `position_authority.trade_generation == session.trade_generation`, so retired tg18 authority blocked tg19 START.

## Correction

- Generation-align embedded Position Authority before use; fall back to generation-scoped store read.
- `reconcile_position_authority_for_clean_start_gate`: ingest REST preflight via `_ingest_position_authority_from_bundles` before flat eligibility.
- Preflight snapshot honors `positions_read_ok` / `open_orders_read_ok`.
- Flat-reconcile trace wrapper resolves Position Authority when caller passes `None`.

## Verification

- `test_hlm_clean_start_stale_position_authority_incident_v1.py` (cases A–D)
- `test_hlm_real_clean_start_three_trades_v1.py`
- `test_hlm_p1hec_flat_position_reconcile_v1.py`
- **21 passed**

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-unified-clean-start-stale-position-authority-20261212T1000Z` | Unified pre-change (`9613de27`) |
| `recovery-hlm-unified-clean-start-stale-position-authority-20261212T1005Z` | Unified correction `43d5a110` |
| `recovery-pre-hlm-clean-start-stale-position-authority-20261212T0930Z` | Non-unified branch pre-change (`ae8f82d9` parent) |

## Production auto-recovery (tg19 persisted state)

After deploy, next successful START preflight should:

1. Ingest flat REST into tg19 Position Authority (stale tg18 embed ignored).
2. Pass `clean_start_gate` when accounting/ownership allow.
3. `clear_active_trade_execution_state` removes stale embed and `worker_last_tick` snapshot.

**Not automatic without deploy.** No production restart or session edit in this change.

## Remaining historical blocker note

Persisted tg18 embed includes `accounting_long_mismatch`. With **explicit** `worker_accounting` long 500 at gate, START remains blocked (`position_authority_conflict`). Normal START path passes no worker accounting at clean-start gate (tg19 ingest is conflict-free); post-gate `reconcile_stale_worker_accounting_before_new_entry` handles ledger retirement separately.

## Production file delta (deploy scope only)

- `dashboard/research_charts/hlm_live_flat_position_reconcile_v1.py`
- `dashboard/research_charts/hlm_live_real_clean_start_v1.py`

## Rollback

Checkout pre-change tag `recovery-pre-hlm-clean-start-stale-position-authority-20261212T0930Z` for the two production modules above.