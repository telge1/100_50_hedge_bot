# P1HF-B recovery checkpoint

**Tag:** `HLM_P1HFB_AUTONOMOUS_WORKER_AND_WS_FIRST_FILL_DETECTION_PASS`  
**Entry freeze preserved:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd`  
**Report:** `HLM_P1HFB_AUTONOMOUS_WORKER_AND_WS_FIRST_FILL_DETECTION_PASS.md`

## Activate (post-deploy restart)

Default: autonomous worker **on**, **observe-only** (no auto hedge).

```bash
# optional disable
export HLM_AUTONOMOUS_WORKER_ENABLED=1
export HLM_AUTONOMOUS_OBSERVE_ONLY=1
systemctl --user restart dashboard.service   # operator only
```

## Verify

- `GET /api/research/hlm/worker/status` → `autonomous_worker_live.running`
- Pending session without browser: REST sweep / WS wake → `autonomous_fill_timing` audit lines