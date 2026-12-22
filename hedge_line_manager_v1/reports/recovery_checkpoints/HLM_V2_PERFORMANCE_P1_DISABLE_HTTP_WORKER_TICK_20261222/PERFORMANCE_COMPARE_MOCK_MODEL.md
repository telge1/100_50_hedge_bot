# Mock lifecycle cadence model (before vs after)

Identical assumptions: REAL active, `ensureRealPoll` running, light poll **1000 ms**, full refresh divisor **40**, 20s timer interval **unchanged**.

| Metric | Before (`worker_tick: true` on 20s timer) | After (`worker_tick: false` on 20s timer) |
|--------|-------------------------------------------|-------------------------------------------|
| Light polls / min | 59 coalesced | 59 (unchanged) |
| Scheduled full @ 40s (`worker_tick: false`) | 1 | 1 (unchanged) |
| 20s timer full POSTs / min | 3 | 3 (unchanged) |
| **HTTP `worker_tick: true` / min** | **3** | **0** |
| Autonomous in-process worker | unchanged (not gated by this JS flag) | unchanged |
| Event-driven full refresh (`worker_tick` explicit elsewhere) | unchanged | unchanged |

**REST reads / lock metrics:** not exercised in this static gate; production trace class (TG42 audit) showed redundant long `span_worker_tick_done_ms` on periodic HTTP ticks — removal target per WORKER_PERFORMANCE_MINIMAL_DESIGN operator verification.

Post-change: `realStatePostBody` sets `worker_tick: false` when opts pass `worker_tick: false` (`opts.worker_tick !== false` → false).