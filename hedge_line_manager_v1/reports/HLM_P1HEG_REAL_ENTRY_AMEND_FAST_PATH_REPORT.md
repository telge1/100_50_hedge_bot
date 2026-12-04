# HLM P1HE-G — REAL Entry Amend Fast Path

**Base production:** `2f3d4398`  
**Latency audit (before):** `7a28741f` / P1HE-F report  
**Status:** `HLM_P1HEG_REAL_ENTRY_AMEND_FAST_PATH_PASS` (fake-transport verified)

## Summary

Replaced operation-specific amend reconciliation and pre-amend terminal polling with a price-confirm fast path. `New` + matching limit price after tick normalization ends the amend immediately. No artificial 8s post-amend terminal wait or mandatory 4s pre-amend terminal poll when the pending entry order is bound.

## Before (P1HE-F audit — live drag)

| Stage | Approx. delay |
|--------|----------------|
| Pre-amend `reconcile_pending_entry_session` | up to **4s** (`resolve_order_terminal`) |
| POST `/v5/order/amend` ACK | **~301 ms** (exchange) |
| Post-amend `_wait_for_order_terminal` | up to **8s** |
| UI `refreshRealState` / readiness | **~2406 ms** (5 REST) |

## After (isolated fake transport — not live latency)

Measured via `test_hlm_p1heg_real_entry_amend_fast_path_v1.py` and session tests with `_FastAmendOM`:

| Check | Result |
|--------|--------|
| Post-amend 8s terminal poll | **Removed** (`confirm_entry_limit_amend`) |
| Pre-amend 4s terminal poll on bound order | **Skipped** (`pending_entry_pre_amend_reconcile`) |
| `New` + confirmed price | **Immediate success** |
| ACK without price on book | **UNKNOWN** (fail-closed) |
| Two sequential amends | Same `orderId`, two amend POSTs |
| REST read dedup | Single open-order fetch reused in pre-amend + preflight |

**Note:** Fake-transport timings do not predict live end-to-end latency; network and Bybit remain dominant in production.

## Code touchpoints

- `hlm_live_entry_amend_confirm_v1.py` — amend price confirmation
- `hlm_live_real_execution_v1.py` — amend dispatch + confirm
- `hlm_live_pending_entry_v1.py` — `pending_entry_pre_amend_reconcile`
- `hlm_live_real_session_v1.py` — pre-amend fast path + timing
- `hlm_entry_amend_timing_v1.py` — monotonic spans, REST counts
- `hlm_live_service_v1.py` — `light_amend_refresh` on real state
- Frontend: `research_charts.js`, `hlm_hedge_manager_v1.js` — immediate HLM-exit drag, light state refresh on success
- Prepared overlay guard: `hlm_sim_overlays_v1.py`, `hlm_prepared_entry_drag_v1.py`

## Tests

`dashboard/research_charts/tests/test_hlm_p1heg_real_entry_amend_fast_path_v1.py`  
Plus updated `test_hlm_p1h_entry_amend_v1.py`, `test_hlm_p1heb_limit_amend_validation_v1.py`.

## Safety

No exchange writes from this change set in CI. `HLM_AUDIT_READ_ONLY=1` / `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` respected in tests. Terminal reconciliation for non-amend operations unchanged.