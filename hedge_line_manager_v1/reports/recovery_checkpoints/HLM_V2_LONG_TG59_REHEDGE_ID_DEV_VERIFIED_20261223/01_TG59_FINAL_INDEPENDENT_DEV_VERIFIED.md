# TG59 — final independent DEV verification

**Verdict:** `TG59_INDEPENDENT_DEV_VERIFIED`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED  
**Baseline:** `38f19a3d51ca007de276681383498c55a36e88a1` (TG58)  
**SHORT:** untouched

## Runtime correction (+17 / −1 lines, 2 files)

| File | SHA256 |
|------|--------|
| `hlm_live_rehedge_prepare_v1.py` | `78bcf459c084c5558243c69f67926b20cdb4cda4cf6672c38413e544ccb25faf` |
| `hlm_live_rehedge_execution_v1.py` | `02ba7fc4901dd85095e6b58627a9b08e015f7f82f76bfd458fcd28c761541a23` |

`resolve_order_link_generation` → `prepare_automatic_rehedge(..., generation=link_gen)`; prepare passes `generation` into `hedge_line_order_link_id`.

## Mandatory regression batch — 36/36 PASS

TG59×6, TG58×7, TG55×3, TG56×4, TG57×16 (see QA_PENDING checkpoint test list).

## Baseline-identical failures (broader suite, unchanged on `38f19a3d`)

1. `test_hlm_dynamic_rehedge_v1.py::test_rehedge_fill_cancels_close_rest_plan`
2. `test_hlm_real_test_03_v1.py::test_executor_surfaces_bybit_rejection`
3. `test_hlm_real_test_03_v1.py::test_executor_success_exchange_accepted`
4. `test_hlm_tg26_final_gate_rehedge_worker_integration_v1.py::test_tg26_worker_rehedge_accounting_persisted_and_be_amendments`

## Baseline-identical collection error

- `test_hlm_rehedge_after_tp_ack_staging_v1.py` — `ImportError: CONFIRMED_ACTIVE` from `hlm_central_state_snapshot_v1` (module export drift; unchanged on baseline).

## Remaining risks

- LIVE TG63 session **`REHEDGE_REJECTED`** requires **separate operator recovery**; deploy alone does not retry.
- Chart refresh audit (RCA part B) out of scope for this correction.
- LIVE Re-Hedge after deploy not claimed from pytest alone.

## Production compatibility (read-only)

Current :3000 matches TG58 deploy on bridge/session/exit stack; re-hedge modules still pre-TG59 (`0e1ebc5a…` / `48138088…`). TG59 deploy replaces **2 files** per `tg59_two_file_runtime.sha256` atop TG58 stack (`tg59_production_stack_compatibility.sha256` — **8/8** post-deploy).