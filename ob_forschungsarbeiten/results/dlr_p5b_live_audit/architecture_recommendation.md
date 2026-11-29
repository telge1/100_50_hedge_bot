# DLR-P5B architecture recommendation

```
[EXISTING] Browser Research Charts (research_charts.js)
    │ obl.enabled + depth 0|1000
    ▼
[EXISTING] FastAPI POST /api/research/ob1000/lease + GET ob1000-levels
    ▼
[EXISTING] ob1000_on_demand.py → Unix socket
    ▼
[EXISTING] orderbook_v2_live (ram-only) + FullBookOnDemandManager
    │ WS orderbook.full.{symbol}
    │ FullBookState.mid() = (bb+ba)/2
    ▼
[NEW_COMPONENT_REQUIRED] Per-symbol 1s mid ring + warmup gate (in collector)
    ▼
[REUSABLE] dlr_p4.features._range_vol + frozen M1 (DOGE coefs)
    ▼
[NEW_COMPONENT_REQUIRED] Market Activity API (read-only, symbol-scoped)
    ▼
[OPTIONAL] Dashboard overlay (poll 15–60s, not 2s)
```

**Do not:** second WS, frontend feature math from level polls, candle substitute, CH OB200 aggregate as mid SoT.

**Status:** `DLR_P5B_LIVE_INFRASTRUCTURE_REUSE_FEASIBLE_WITH_LIMITATIONS`