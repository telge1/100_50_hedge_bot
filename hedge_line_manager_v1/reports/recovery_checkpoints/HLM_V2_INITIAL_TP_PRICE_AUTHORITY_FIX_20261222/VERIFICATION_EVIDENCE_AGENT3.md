# Agent 3 — independent final verification (accepted)

**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED**  
**Verdict:** **`INITIAL_TP_PRICE_AUTHORITY_FIX_DEV_VERIFIED`** (operator acceptance 2026-12-22)

## Scope reviewed

- Exchange authority path (`hlm_live_initial_long_tp_authority_v1.py`) — no W4 on REAL confirmed leg; exit-state-only alignment after rejected amend.
- Worker race persist-order (`hlm_live_preview_sync_v1.py`, `hlm_live_preview_drag_v1.py`) — REAL drag does not persist exit-state before exchange confirmation.
- Regression: **21/21** (`test_hlm_initial_tp_price_authority_fix_v1.py` + `test_hlm_initial_tp_worker_window_authority_v1.py`).

## Confirmed invariants

1. Both race windows closed at source (premature exit persist on drag; stale exit driving worker authority before confirm).
2. Successful amend persists via existing operator path only; no double persist on drag apply for REAL.
3. PREPARE / non-REAL drag behavior unchanged (`persist_exit_state=True` default).
4. No worker authorization, worker tick, lock, or REST additions.

## Preserved limitations (not regressions)

- Worker realtime suite: **7 passed**, then **hang/timeout** on 8th test in this environment (baseline-identical).
- REAL session helper for drag gate (not raw session-doc-only check) — per approved minimal plan.
- LONG battery: **2** known BE-overlay failures under `HLM_FORBID_LIVE_EXCHANGE_WRITES` (documented baseline).
- TG24B `test_server_editable_flag_and_frontend_drag_routes_operator_amend` — pre-existing fixture (`chart_line_unified` role), not introduced by this diff.

## Baseline

| Item | Ref |
|------|-----|
| Pre-change | `recovery-pre-initial-tp-price-authority-fix-1ad59428-20261222T0905Z` → `1ad59428` |
| Overlay matching (prior) | `1ad59428` |