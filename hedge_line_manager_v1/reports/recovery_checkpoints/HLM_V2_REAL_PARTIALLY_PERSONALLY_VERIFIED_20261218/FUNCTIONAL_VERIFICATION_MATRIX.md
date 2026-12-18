# F3 — December 18 REAL functional verification (trade_generation 10)

**Symbol / setup:** DOGEUSDT, `hlm-dogeusdt-baee881d-live`  
**Trade generation:** **10** (false flat → **11** after incident)  
**Scope:** Operator partial REAL verification — **not** full lifecycle sign-off.

## Personally verified or runtime-evidenced (working)

| Function | Status | Evidence class |
|----------|--------|----------------|
| Chart line definition | Verified | Operator Dec 18 chart session |
| Chart line dragging (pre-REAL) | Verified | Prior chart recovery + Dec 18 |
| RESET SETUP | Verified | Operator |
| REAL START | Verified | REAL session tg10 active pre-incident |
| Primary LONG entry | Verified | Exchange + session backup |
| Initial Hedge Open order creation | Verified | Order `86c32f21-…` |
| Hedge Open fill | Verified | WS/trace Dec 18 ~09:00 UTC |
| SHORT position confirmation | Verified | Position WS 250 @ 0.04591 |
| Partial TP order creation | Verified | Order `a8c62c95-…` |
| Re-Hedge order creation | Verified | Order `b722684a-…` |
| Exchange order binding | Verified | Session `order_map` pre-flat backup |
| Combined Break-Even display | Verified | Operator ~0.046142 |

## Known failures / limitations (tg10)

| Item | Notes |
|------|--------|
| Partial TP REAL chart dragging | Fails — preview/DRAFT drawing ownership |
| Re-Hedge REAL chart dragging | Fails — same class |
| Canonical REAL exit overlays | Missing / not adopted on client during tg10 (`hlm_exit_kind` gap) |
| False flat reconciliation | ~09:01:40Z cleared session despite 500/250 accounting |
| `api.py` deployment provenance | Byte-stable on prod; GOLDEN `b935c510` diff unresolved |
| Full REAL lifecycle | **Not** verified (no close-rest / full retirement sign-off) |

## Related read-only analyses

- `../HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218/HLM_V2_REAL_PARTIAL_TP_REHEDGE_DRAG_RCA_20261218.md`
- `HLM_V2_CHART_RESTORATION_PLAN_READ_ONLY_20261218.md` (same parent folder as chart recovery)