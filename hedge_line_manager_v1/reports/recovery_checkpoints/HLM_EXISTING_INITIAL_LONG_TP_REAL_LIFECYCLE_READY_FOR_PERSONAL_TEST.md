# HLM — Existing initial long TP REAL lifecycle ready for personal test

**Status:** `HLM_EXISTING_INITIAL_LONG_TP_REAL_LIFECYCLE_READY_FOR_PERSONAL_TEST`  
**Base:** `739eb9003c88fce61b6f3531a9d38b147c5d87ef` (BE exit overlays + confirmed `exit_legs`)  
**Prior RCA:** `HLM_EXISTING_FUT_TP_REAL_LIFECYCLE_ROOT_CAUSE_IDENTIFIED`  
**Constraints honored:** No deploy, restart, production flag changes, pool changes, or live Bybit writes.

---

## Summary

Wired existing blue **`initial_long_tp`** drawing into REAL execution without a second TP architecture:

- Chart authority → preview/exit state (`hlm_live_initial_long_tp_authority_v1.py`, preview sync/rebind, assign hook).
- Coordinator actions **`INITIAL_LONG_TP_SYNC`** (S3 long-only) and **`INITIAL_LONG_TP_SETUP_COMPLETION`** (long flat, initial phase).
- Scoped authorization (`hlm_live_real_initial_tp_authorization_v1.py`) — does **not** enable global legacy dependent writes.
- Worker initial sync via **`plan_real_initial_long_tp_sync`** + **`plan_initial_long_tp_exit_sync`** + existing **`sync_dynamic_exits_to_real_exchange`** / **`build_e1_full_long_tp_trading_stop`**.
- Confirmed **`exit_legs.long_tp`** with **`exit_phase_owner: initial`** (739eb900 leg records).
- Pre-hedge blue drag → **`live_real_exit_drag`** when REAL session active (exchange amend, not preview-only).
- Initial-phase overlay: single **`long_tp`** hline when confirmed (no combined BE).
- Setup completion: coordinator-gated **`reconcile_initial_long_tp_setup_completion`** + **`process_long_exit_order_cleanup_tick`** for hedge cancel (narrow path).
- Post-hedge: existing **`arm_dynamic_exits_on_session`** + dynamic BE sync unchanged.

---

## Focused tests (`test_hlm_real_initial_long_tp_lifecycle_v1.py`)

| Scenario | Result |
|----------|--------|
| A — Initial placement (coordinator, Full TP payload, leg metadata, overlay) | **PASS** |
| B — Amend + no duplicate worker submit | **PASS** |
| C — Initial TP wins → setup completion + hedge cleanup hook | **PASS** |
| D — Hedge fill → `dynamic_exits_armed` + dynamic exit plan | **PASS** |
| G — No TP before long fill; TP after fill | **PASS** |

**Regression (unchanged):** `test_hlm_real_be_exit_overlay_integration_v1.py`, `test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py` — **PASS**.

**Mocked exchange evidence:** `InitialTpTransportOM` records `POST /v5/position/trading-stop` with `positionIdx: 1`, `tpslMode: Full`, `takeProfit` at chart price.

---

## Remaining limitations

- Scenarios E (race) and F (delayed REST) are partially covered by skip/pending-rest gating logic; no dedicated dual-fill integration test in this bundle.
- Coordinator main state still derives from session **`position_authority`** / **`accounting`** on `session_doc` (production worker should continue to keep these aligned with confirmed snapshot).
- Blue hedge hline may still render alongside confirmed **`hlm-exit:long_tp`** overlay until UI dedupe (exchange authority is `exit_legs`).
- No browser E2E or full regression in this change set.

---

## Key files

- `hlm_live_initial_long_tp_authority_v1.py`
- `hlm_live_real_initial_tp_authorization_v1.py`
- `hlm_trade_coordinator_v1.py` (new actions)
- `hlm_exit_sync_v1.py` (`plan_initial_long_tp_exit_sync`)
- `hlm_live_real_exit_lifecycle_v1.py` (`plan_real_initial_long_tp_sync`)
- `hlm_live_real_exit_sync_v1.py` (initial auth branch)
- `hlm_live_real_worker_bridge_v1.py`
- `hlm_live_preview_drag_v1.py`, `hlm_live_real_be_exit_overlay_v1.py`
- `hlm_live_real_execution_v1.py` (direct Full trading-stop amend when no order id)