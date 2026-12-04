# COLS V1 — Simplified scope (binding)

**Branch:** `feature/hlm-cols-v1-consolidated-chart-order-lines`  
**Production:** unchanged · no merge · no restart · no exchange writes from dev  
**Reference:** REAL Long Limit (`stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`)

## Seven requirements only

| # | Requirement | Minimal approach |
|---|-------------|------------------|
| 1 | H-lines draw reliably | Keep optimistic paint + workspace persist (existing path) |
| 2 | First right-click assign works | **Keep** per-client persist map + deferred assign (no 10s timeout loop) |
| 3 | Move lines smoothly | User hline: local drag + persist; REAL/prepared: existing drag paths — **no new drag framework** |
| 4 | Prepared Hedge Open + Prepared TP updatable | **Existing** preview drag / prepared paths — verify only |
| 5 | Hedge stop after long fill | **Existing** worker + P1HFG/P1HFL-H — do not redesign |
| 6 | Active hedge stop like long limit | **Reuse** `hlm-exit` drag → amend on release; **native `triggerPrice` amend** when flag on (else legacy CR until flag approved) — mirror entry preflight/confirm/inflight, **no auto-CR after native failure** |
| 7 | Chart / panel / Bybit in sync | **Existing** `order_map`, adapter overlays, refresh after assign/drag — **no global refresh refactor** |

## COLS commits — keep vs drop

| Change | Verdict | Reason |
|--------|---------|--------|
| `_hlinePersistByClientId` + deferred assign | **KEEP** | Directly fixes #1–#2 |
| `prepareHlmAssign` / `executeAssignRequest` | **KEEP** (small) | Wires #2 without duplicate clicks |
| `requestOverlayRefresh` scheduler | **REMOVED** | Avoided extra framework; assign uses existing `refreshOverlaysVisible` |
| Native `triggerPrice` + flag OFF | **KEEP** | #6 parity with long limit; CR remains default until enable |
| Separate `hlm_live_hedge_native_trigger_amend_v1` module | **KEEP** | Thin adapter; no second state layer |
| COLS browser baseline stub | **KEEP** | Targeted verification only — not architecture |
| `HLM_COLS_V1_DEVELOPMENT_PROGRESS` (COLS framework) | **Superseded** by this doc |
| Lock split, SSOT tables, COLS “7 phases”, iframe sync project | **DO NOT START** | Out of scope |

## Explicitly unchanged

- REAL Long Limit entry create / amend / cancel / fill path  
- Pool, orderbook, indicator systems  
- P1HFL-I safety gates, UNKNOWN reconciliation, duplicate protection  
- REAL partial TP amend: **BLOCKED**  
- Close rest, re-hedge, combined BE: **disabled**

## Verification (required, narrow)

- Isolated browser: draw → immediate assign (× several)  
- Prepared hedge open/TP drag  
- Fake-exchange native hedge amend (flag=1): one amend per release, no create/cancel  
- Existing regression slice + full bundle before any deploy  

## Status

**`HLM_COLS_V1_SIMPLE_STABLE_FAST_CANDIDATE_READY`** — narrow harness/E2E + H1 regression evidence on `09231668`; production unchanged (no merge/restart; native amend flag remains OFF until explicit enable).