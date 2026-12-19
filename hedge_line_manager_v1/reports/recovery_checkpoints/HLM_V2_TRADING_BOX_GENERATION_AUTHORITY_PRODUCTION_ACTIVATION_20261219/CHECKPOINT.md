# HLM V2 — Trading Box generation authority — production activation

**Status:** **PRODUCTION_ACTIVATED** @ `88f23e4e` (evidence `ACTIVATION_EVIDENCE.txt`, UTC 2026-12-19T17:01:24Z, MainPID `282303`)  
**Mode:** CONTROLLED — PRODUCTION ACTIVATION (operator-authorized restart only)  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5**

| Item | Value |
|------|--------|
| **Authorized candidate SHA** | `88f23e4e9f43afebeb42e6c16010c69ab01330c0` |
| **Branch** | `hlm-v2` |
| **Canonical root** | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Prior prod restart SHA** | `9cb5becb97a98e12ed311f85aa9ac158ddda14d9` |
| **DEV_VERIFIED** | `recovery-hlm-v2-trading-box-generation-authority-dev-verified-20261219` |
| **Deployment recovery tag** | `deployment-recovery-hlm-v2-trading-box-generation-authority-20261219` (on post-activation evidence commit) |

## Functional scope (activation)

Trading Box `_pick_order_map_row` current-generation-only binding (`hlm_trading_box_v2_authority_v1.py`). No new guards. Cumulative bytes since `9cb5becb` on disk (UI/LOG-3/post-trade/clean-start harness paths in 1038 manifest).

## Rollback

| Action | Ref |
|--------|-----|
| Code rollback (trading-box only) | `recovery-pre-hlm-v2-trading-box-generation-authority-20261219T163500Z` → `024a5559` |
| Prior prod-aligned tree | `9cb5becb` + `deploy_production_source_9cb5becb.sha256` |
| Service | Redeploy prior manifest + `systemctl --user restart dashboard.service` (separate operator authorization) |

## Production actions authorized in this assignment

- `systemctl --user restart dashboard.service` after pre-restart flat preflight PASS  
- No exchange writes, no REAL START, no new trades