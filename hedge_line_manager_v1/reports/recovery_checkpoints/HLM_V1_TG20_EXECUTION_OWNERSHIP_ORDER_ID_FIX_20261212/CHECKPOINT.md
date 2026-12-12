# HLM V1 — tg20 execution ownership (empty orderLinkId) — dev checkpoint

**Date:** 2026-12-12  
**Branch:** `feature/hlm-unified-direction-integration-v1`  
**Pre-change recovery tag:** `recovery-pre-hlm-tg20-orderid-execution-ownership-20261212T0949Z`  
**Incident:** REAL LONG tg20 partial TP `7da3d3dd` / order `8b935c01` quarantined as `unknown_order_link`

## Production disarm (completed)

- Exchange flat confirmed (DOGEUSDT LONG 0 / SHORT 0, no open orders) before service change.
- Restored `~/.config/systemd/user/dashboard.service.d/zz-hlm-unified-controlled-deploy-disarm.conf`.
- `systemctl --user restart dashboard.service` → MainPID **779586** (prior **772228**).
- Verified: `HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`, `HLM_EXECUTION_TRACE_MODE=FULL`, `HLM_AUTONOMOUS_OBSERVE_ONLY=1`, `/api/health` 200.
- **No** session reset, **no** production accounting mutation, **no** code deploy to :3000.

## Root cause

`classify_event_ownership` required parseable `orderLinkId`. Bybit trading-stop partial TP emits **empty** `orderLinkId` while `orderId` is bound in session `order_map`.

## Correction (dev worktree only)

Shared resolver: `find_session_order_id_bindings`, extended `classify_event_ownership(order_id, session_doc, position_idx, side)` with `resolution: order_id`. Wired in worker WS path and REST execution recovery.

## Offline tg20 accounting (canonical ledger replay)

| # | execId | orderId | Action | Side | Qty | Price | Fee |
|---|--------|---------|--------|------|-----|-------|-----|
| 1 | cbeb11af… | cde9365b… | MAIN_LONG_OPEN | Buy | 500 | 0.04768 | (ledger) |
| 2 | 5a4261c4… | c2d068f5… | HEDGE_OPEN_50 | Sell | 250 | 0.04768 | (ledger) |
| 3 | 7da3d3dd… | 8b935c01… | HEDGE_CLOSE_25 | Buy | 125 | 0.04767 | 0.00327732 |

**Post-fill ledger:** LONG 500 / SHORT 125.

### Later WS executions (~09:38 UTC) — unresolved ownership

| execId | orderId | Side | Qty | Price | HLM verdict (without fix) |
|--------|---------|------|-----|-------|---------------------------|
| 3aec0b2f… | 3aec0b2f… | Buy | 125 | 0.04767 | **Not in order_map** — external / manual / native child — **quarantine** |
| a49dd062… | 7aaf5e20… | Sell | 375 | 0.04766 | **Not in order_map** — **quarantine** |

No fabricated assignment. These likely closed remaining exposure on exchange; **no** supported auto-reconcile to HLM orders without proven binding.

## Expected post-partial BE (existing formulas, offline)

See commit-time script output in delivery report (`DL-007` long TP / short SL, `close_rest_offset_pct` 0.5%).

## Tests

`dashboard/research_charts/tests/test_hlm_tg20_execution_ownership_order_id_v1.py` (+ `test_hlm_p6_ws2_central_position_order_authority_v1.py` regression).

## Runtime deployment delta

**None on production :3000** — disarm-only restart. Candidate commit on unified dev branch awaits operator approval.