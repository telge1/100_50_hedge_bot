# HLM V1 P6-WS-5 — Authoritative chart and panel projection

## Canonical contract

`hlm_live_real_projection_v1.build_canonical_real_projection` — Position Authority + Order Authority → panel `position`, `canonical_projection`, hedge order display.

## Consumers

- `enrich_hlm_status_from_real_session`
- `_live_real_state_light` (`canonical_projection`)
- `build_real_hedge_open_overlay` / `build_real_market_entry_fill_overlay`
- `enrich_real_open_pnl_status_fields` (authority fallback + combined open P&L)
- `hlm_hedge_manager_v1.js` primary entry display + cache bust `hlm-p6-ws5-canonical-projection-20261211`

## P6-WS-4 follow-ups

- Dedupe-without-fill: `reconcile_recovery_exec_state` verified in tests.
- Accounting incomplete at flat release: archival metadata recorded; post-release ledger recovery requires pre-release execution recovery (documented limitation).

## SHORT

Same projection module + `resolve_direction_ws_contract`; frontend uses `primary_entry_*` compatibility fields.