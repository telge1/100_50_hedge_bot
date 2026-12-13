# HLM Modular V2 — Phase 1e.1 Observability reliability

**Status:** Development verified (not personally REAL verified)  
**Pre-change base:** `c371fbdd` (audit 1d)  
**Pre-tag:** `recovery-pre-hlm-modular-v2-phase1e1-observability-reliability-20261213T203959Z`  
**Functional commit:** _(recorded after commit)_

## Reproduced (pre-fix, Phase 1d)

- OBS-01: stale `QueueListener` thread after `force=True`.
- OBS-02: `atexit._ncallbacks()` grew on each configure.

## Regression

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **107 passed** |
| Mandatory legacy bundle + P5 isolated | **63 passed** (unchanged expectations) |

## Benchmarks (isolated, tmp log root)

| Workload | Result |
|----------|--------|
| 500 enqueue median / p95 | ~12µs / ~16µs |
| 10k burst | ~86k events/s producer-side |
| FD count (files on) | 24 → 46 configure → 24 shutdown |
| Listener threads | 0 → 1 → 0 after shutdown |