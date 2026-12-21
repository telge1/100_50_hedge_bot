# TG40 accounting recovery (production, disarmed)

**Date:** 2026-12-21
**Operator action:** `tg40_accounting_recovery_20261221`
**No application code changes.** REAL remains disarmed. No REAL rearm, no automatic START.

## Baseline

- Production dashboard: `9526fe27`; repo HEAD at recovery: `56020ad6` (branch `hlm-v2`, canonical preflight PASS)
- Recovery tag: `recovery-pre-hlm-tg40-accounting-recovery-20261221T190101Z` → `56020ad6`, pushed and remote-verified (`git ls-remote`)

## Pre-recovery state (verified before mutation)

- Session TG40 `FLAT_EXCHANGE_FLAT_ACCOUNTING_RECOVERY_PENDING`, `entry_terminal_outcome=position_flat_externally`
- Ledger TG40: 7 fills (MAIN_LONG_OPEN 500, HEDGE_OPEN_50 250, HEDGE_CLOSE_25 125, HEDGE_FINAL_CLOSE 3+6+10+106=125 — 4 unique SHORT-SL execs, each exactly once); ledger LONG 500 / SHORT 0; fees 0.02627352
- `attributed_external_closures` TG40: [] (manual LONG close unbooked)

## REST verification before mutation (read-only)

- Positions DOGEUSDT: LONG size 0, SHORT size 0; open orders: []
- `GET execution/list` orderId `d33d50f5-fc42-4137-8127-37e70c6aa9f4`: exactly 1 row —
  exec `de473e9f-a69c-529b-8ec4-9541d756c49b`, Sell 500 @ 0.04774, fee 0.0131285 USDT,
  execTime 1797877032723, `createType=CreateByClosing`. Matches WS evidence exactly.

## Procedure (TG28/TG32 documented mechanism, stopped service)

1. Disarm: `zzzz-hlm-v2-real-activation.conf` → `.disabled_20261221T190101Z_tg40_accounting_recovery_disarm`; `daemon-reload`; stop `dashboard.service` (3001/3002 untouched).
2. Backup while stopped: `pre_recovery_snapshot/session.20261221T190101Z.json` (sha256 `42115a5b…`), `ledger.20261221T190101Z.json` (sha256 `4940cd1a…`).
3. In-process with REAL writes forced 0 in env: re-verify REST row → `merge_operator_attributed_external_closures` (tg40, order `d33d50f5…`, exec `de473e9f…`, position_idx 1, `external_manual_close`) → `maybe_finalize_flat_accounting_recovery_at_worker_tick` (executor=None → canonical read-only OM).
4. Restart service disarmed; verify MainPID listener :3000, health 200, env `HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`, `HLM_AUTONOMOUS_OBSERVE_ONLY=1`.

## Result

- External recovery applied exactly once: `MAIN_LONG_CLOSE` 500 @ 0.04774, fee_booked 0.0131285 (`rest_fee_booked`, `EXTERNAL_ATTRIBUTED`), ledger 0/0 at finalize.
- `finalized=true`, session `trade_generation=41`, `entry_submit_status=ENTRY_POSITION_FLAT_RECONCILED`, `accounting_recovery_pending` cleared, `exchange_flat_accounting_incomplete` cleared.
- Active ledger TG41 fills [] (canonical retirement after flat accounting; same shape as TG32).
- Evidence: 7 pre-recovery fills (incl. 4 SHORT-SL) + 1 attributed manual close; total fees 0.02627352 + 0.0131285 = **0.03940202 USDT**.
- No exchange writes. No REAL rearm.

## Rollback

Restore `pre_recovery_snapshot/` session+ledger with service stopped; re-enable REAL only under separate operator approval.
