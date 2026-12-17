# Personally verified REAL functionality — TG5 (trade_generation 5)

**Scope:** Operator-reported productive REAL behavior on 2026-12-17. **Partial** — items marked **PENDING** were not personally confirmed end-to-end.

| ID | Function | Status | Notes |
|----|----------|--------|-------|
| RS | REAL START | **VERIFIED** | Trace: clean generation sync tg5, `MAIN_LONG_OPEN` coordinator gate authorized ~`11:43:01Z` |
| LE | LONG entry submission + confirmed fill | **VERIFIED** | Market/open path; WS execution parsed order_id in trace window |
| HO | Hedge Open 50% submission + confirmed fill | **VERIFIED** | Operator + exchange observation |
| PT | Partial TP placement | **VERIFIED** | Conditional / trading-stop path |
| PTA | Manual Partial TP amendment | **VERIFIED** | Chart amend before fill |
| PTF | Partial TP confirmed fill | **VERIFIED** | ~`11:48:36Z` UTC region (RCA window) |
| RH | Re-Hedge order placement | **VERIFIED** | Order on book |
| BE | Dynamic break-even calculation | **VERIFIED** | Economics / combined BE path active in trade |
| DLT | Dynamic LONG TP placement | **VERIFIED** | Placed on chart/backend |
| DSS | Dynamic SHORT SL placement | **VERIFIED** | Placed on chart/backend |
| FC | Complete closure both legs (exchange flat) | **VERIFIED** | REST/PA 0/0; operator confirmed flat |

## Pending personal verification

| ID | Function | Status |
|----|----------|--------|
| E | Initial LONG TP cancelled when dynamic BE exits replace it | **PENDING** |
| F | Re-Hedge **confirmed fill** | **PENDING** |
| G | Second productive REAL START after completed trade | **PENDING** |

## Known defects (documented — not fixed in this baseline)

See `KNOWN_DEFECTS_AND_PENDING.md`.