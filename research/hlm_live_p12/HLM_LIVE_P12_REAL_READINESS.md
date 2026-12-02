# HLM-LIVE-P12 — REAL Readiness (pre-arm)

**Date:** 2026-12-02  
**Pool baseline (untouched):** tag `stable-pool-runtime-browser-verified-20261202` (`3d0a77a5`)  
**Production runtime:** no restart in P12; REAL flags **not** enabled on `:3000`.

## P11E tests D–G

| Test | Status |
|------|--------|
| D — Initial TP drag / trading stop | **PASS** |
| E — Partial entry + initial TP | **PASS** |
| F — Close cycle remains dynamic BE | **PASS** |
| G — Initial TP after hedge fill flattens short | **PASS** (mock DL-007 remainder) |

## Mock REAL lifecycle

P11C deferred auto-hedge + P11E initial/dynamic exit + P11F reset: **PASS** (pytest).

## Bybit preflight (DOGEUSDT, Q0=400)

Read-only `build_real_preflight`: **`ok: true`** at capture time.

- No open DOGE position / orders on account (`position_conflict: false`).
- `planned_qty_checks` for Q0=400: main long + hedge_open_50 exchange_ok.
- `available_margin_usdt` captured in operator checkpoint (not stored in git).

## REAL arm (prepared, NOT active)

Example drop-in only — **do not** install until operator confirms preflight:

`research/hlm_live_p12/systemd_dropin/hlm-live-p12-real-ready.conf.example`

Production `:3000` today: `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` **unset**.

## Security fix (P12)

Mock initial TP completion: cancel hedge orders **and** flatten leftover short (race with hedge fill).

**P12A:** DL-007 remainder wired — `hlm_exit_remainder_apply_v1.reconcile_initial_long_tp_setup_completion` (mock book + `HlmLiveRealExecutor.submit_dl007_remainder_close` + worker bridge). Tests: `test_hlm_p12a_real_remainder_parity_v1.py`.

Production :3000 needs **systemd restart** to load HLM modules after deploy (no restart in P12A).

**Actual exchange writes in P12:** **0**