# HLM V2 TG36 preview, trading box, chart corrections (DEV)

| Field | Value |
|-------|--------|
| Baseline | `167a86ccbd4fa3491873a154db95653d3b8e58f5` |
| Pre-change tag | `recovery-pre-hlm-tg36-final-corrections-20261221T105800Z` |
| Scope | R1, R2, T1, C1 (+ P1 read-only) |
| Production | **No** deploy / restart / REAL activation |

## Changes

- **R1:** `save_worker_preview_persist` at canonical preview store; worker bridge uses it (no disk revision regression; merge worker fields into on-disk doc).
- **R2:** Passive preview render advances watermark when payload revision is ahead of watermark; still rejects stale-below-watermark presentation.
- **T1:** `_pick_order_map_row` uses `entry_order_link_generation` / logical identity vs `trade_generation` on rows; rejects prior `trade_generation` stamps.
- **C1:** `strategy_preview_order_line_suppressed` + exclusivity hook for filled hedge open / filled partial TP preview hlines.

P1: [P1_PARTIAL_TP_OBSERVABILITY_RCA.md](./P1_PARTIAL_TP_OBSERVABILITY_RCA.md)