# HLM_REAL_ORDER_IDENTITY_AND_INITIAL_TP_EXECUTION_FIX_READY_FOR_PERSONAL_TEST

**Baseline RCA:** `HLM_REAL_INITIAL_TP_AND_HEDGE_OPEN_MISSING_ROOT_CAUSE_IDENTIFIED`  
**Prior production HEAD:** `7be44cb59e3bcb74ec0cad897fcf9981a4c2c982`  
**Status:** Implementation + focused tests (no production deploy)

## 1. OrderLinkId lifecycle (Hedge Open)

- New module: `hlm_logical_order_link_v1.py`
- **Hedge Open 50%** uses `trade_generation` as compact link generation (retry-stable via `logical_order_identities` + `order_map[].generation`).
- **Trade gen 1:** `h:bb600d70:929d07d9` (legacy)
- **Trade gen 12:** `h:bb600d70:dbf09201:g12` (personal incident would not reuse g1)
- Identity persisted **before** HTTP create in `submit_line_order`; `rebuild_order_preparation` accepts `_session_doc_for_order_links`.

## 2. Duplicate 110072 recovery

- `hlm_order_link_duplicate_recovery_v1.py` + hook in `real_submit_prepared_with_fallback`
- Reconcile open/history for same link; bind active match; one explicit generation bump + single retry when historical terminal collision only.

## 3. Other builders (audit)

| Path | Finding |
|------|---------|
| Main long entry | OK — `order_link_generation` / `entry_order_link_generation` |
| Hedge Open | **Fixed** — was default gen=1 |
| Re-Hedge | Uses `entry_order_link_generation + rehedge_cycle_gen` when session present |
| Partial TP / Close rest | Trading-stop prepare; bind uses `entry_order_link_generation` (per-trade via entry gen) — no change |
| Native amend | Unchanged |

## 4. Initial Long TP authorization

- Coordinator: `_maybe_allow_initial_long_tp_sync` in **S3** and **S4** (incl. hedge rejected retry path).
- Worker: `accounting_for_order_functions` builds from `confirmed_position_snapshot` when ledger empty; initial TP auth hydrates from snapshot.

## 5–6. Independence + accounting

- Hedge reject does not block coordinator INITIAL_LONG_TP_SYNC in S4.
- Root cause of worker `long_qty=0` vs snapshot 500: worker ledger not yet ingested while snapshot confirmed on dashboard path; fixed by authoritative accounting merge (not blind ledger replace).

## 7. Panel status

- `build_hedge_panel_status`: hedge rejected / initial TP pending / `execution_blockers` (no false “waiting for long fill” when confirmed long).
- `hlm_live_service_v1` light state passes confirmed long qty into panel.

## 8. BE transition

- Unchanged — `dynamic_exits_armed` / `initial_phase_active` gates preserved.

## 9. Tests

`research_charts/tests/test_hlm_real_order_identity_and_initial_tp_fix_v1.py` — **9 passed**

## Remaining limitations

- Production deploy / personal REAL re-test not run (per constraints).
- Re-Hedge link still uses entry+cycle formula (not trade_generation alone); only hedge-open demonstrated defect fixed.
- DL-008 still runs for non-110072 failures; emergency paths unchanged.