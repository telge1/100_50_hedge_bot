# Deferred — TG61-era latency and chart findings

**Status:** DEFERRED (no implementation in operator acceptance assignment)  
**Runtime authority:** `4b670573` accepted with **minor line-drawing latency** tolerated.

## TG61 context (historical REAL session — RCA only)

Trade generation **TG61** (`hlm-dogeusdt-baee881d-live`, ~17:35–17:39Z on 2026-12-23) was used in **read-only RCA** (`log_audit_TG58_20261223/00_TG58_BE_OVERLAY_REGRESSION_RCA.md`):

- **Finding:** BE exchange orders placed; chart overlays lacked BE kinds (`combined_be` / `long_tp` / `short_sl`) while hedge/partial/re-hedge lines rendered.
- **Remediation deployed:** TG58 (`dynamic_exits_armed` in worker-owned session keys) — part of current eight-file stack.
- **Not reopened** in this acceptance.

## Latency and refresh cadence (TG59 RCA part B — deferred optimization)

Measured/documented mechanisms (no code change claimed here):

- Light REAL state poll ≈ **1 s**; productive overlay refresh debounce/coalesce ≈ **140 ms**; effective overlay refresh cadence in trace ≈ **5.6 s**; worker full poll ≈ **20 s**.
- SSE state push updates panel/trading-box path; overlay HLM kinds historically fed by poll-fetch + push path competition (TG59 alternation analysis).
- **TG60** applies revision monotonic gate before apply — operator accepts resulting **stability**; **residual perceived line-drawing delay** accepted without further tuning.

## Explicitly deferred work items

| Item | Rationale |
|------|-----------|
| Chart performance / overlay latency reduction | Operator accepts current latency |
| Single-producer overlay rewrite (`research_charts.js` §B.4 proposal) | Superseded for now by TG60 revision gate; revisit only with separate approved assignment |
| Flat-session poll note null-metadata hardening | Non-blocking; documented in TG60 DEV_VERIFIED |
| Formal TG60 DISARM deploy lineage artifact | Optional audit nicety; runtime bytes reconciled separately |

## TG63 / rejected Re-Hedge (out of scope)

TG63 `REHEDGE_REJECTED` / Bybit 110072 addressed by TG59 bytes; **session recovery** for an already-rejected intent remains a **separate operator action** — not part of this acceptance.