# HLM V1 P6-WS OBS-C — Chart correlation, performance, diagnostic CLI

**Base OBS-B:** `fbaf45c4`  
**Immutable P6-WS-5:** `aaf5786a`  
**Branch:** `feature/hlm-p6-ws-observability-v1`  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-p6-ws-observability-dev`  
**Pre-change tag:** `recovery-pre-hlm-p6-ws-obs-c-20261211T1456Z`

## Scope

- Chart/panel/overlay correlation via existing projection and overlay paths.
- Stale-generation overlay rejection (`overlay_stale_generation`).
- Frontend clock labels: `Date.now` is wall-clock; `performance.now` is local monotonic.
- Setup-lock hold duration emitted **after** lock release (no disk write inside the lock).
- Read-only CLI `dashboard/research_charts/scripts/hlm_execution_trace_timeline_v1.py`.
- Synthetic logging overhead for OFF / NORMAL / DEBUG / FULL.

## Overhead (400 synthetic emits, this host)

| Mode | emit_sec | per_event_us |
|------|----------|--------------|
| OFF | 0.000193 | 0.48 |
| NORMAL | 0.001078 | 2.70 |
| DEBUG | 0.005023 | 12.56 |
| FULL | 0.004804 | 12.01 |

Writer queue high-water 399 of max 8000 in this burst. No silent retention change.

## Tests

OBS-A/B/C + P6-WS-1..5 + execution-trace + native-amend telemetry: pass.
