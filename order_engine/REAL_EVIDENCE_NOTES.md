# Historical REAL evidence (P2 quick scan)

No dedicated exchange response log archive was found in-repo for fixed_cycle LIVE fills. Summary from code + operational artifacts:

| Area | Evidence | Level |
|------|----------|-------|
| `fetch_positions` / `fetch_open_orders` | Used in HLM reconcile, order_lab P3 exchange check (retCode 0 reads) | **REAL_VERIFIED** (reads) |
| `fixed_cycle_hedge_bot` runtime + `live_bots/*_hedge_bot` | Long-running LIVE hedge deployments; `check_exchange_flat.py` calls `/v5/order/realtime` | **Operational** (no per-order retCode log in git) |
| `dashboard/vendor/core/bybit_order_manager.py` | Legacy bots; extensive POST create paths | **IMPLEMENTED_UNVERIFIED** in tree |
| `orders_hlm_dev` `test_live_bybit_integration.py` | Header states **mocked live — no exchange writes** | **MOCK_ONLY** |
| HLM REAL-TEST-02 | Documented **0 writes** / failed entry | **Failure** (not success proof) |
| Order Lab A/C dry-run | Payload tests only | **MOCK_VERIFIED** |

**Conclusion:** Treat order **writes** as **IMPLEMENTED_UNVERIFIED** until personal Lab REAL runs; **reads** used in production path are **REAL_VERIFIED**.