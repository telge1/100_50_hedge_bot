# HLM Worker (Dev, read-only)

Isolated process for private Bybit WS + HLM accounting. **No order writes.**

```bash
./hedge_line_manager_v1/scripts/run_hlm_worker_dev.sh
./hedge_line_manager_v1/scripts/run_hlm_worker_dev.sh --probe-seconds 15
```

Requires: `HLM_DEV_MODE=1`, credentials via pools `order_settings/env/.env.local`.

See `reports/HLM_D_WORKER_REALTIME_REPORT.md`.