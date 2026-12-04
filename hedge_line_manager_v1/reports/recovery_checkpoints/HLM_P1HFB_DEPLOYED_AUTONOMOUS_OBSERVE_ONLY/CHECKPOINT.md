# HLM P1HF-B deploy checkpoint

**Status:** `HLM_P1HFB_DEPLOYED_AUTONOMOUS_OBSERVE_ONLY_READY`  
**Impl tag:** `HLM_P1HFB_AUTONOMOUS_WORKER_AND_WS_FIRST_FILL_DETECTION_PASS` @ `2cb177f1`  
**Entry freeze:** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd`  
**Production MainPID:** `2511164` (2026-12-04 post-restart)

## Reports

- `HLM_P1HFB_DEPLOYED_AUTONOMOUS_OBSERVE_ONLY_READY.md`
- `HLM_P1HFB_GL_E2E_BYBIT_TRANSPORT_LEAK_RCA.md`
- Preflight SHA: `recovery_checkpoints/HLM_P1HFB_DEPLOY_PREFLIGHT_20261204/`

## systemd (user)

- `dashboard.service.d/hlm-p1hfb-autonomous-observe-only.conf` — explicit `HLM_AUTONOMOUS_WORKER_ENABLED=1`, `HLM_AUTONOMOUS_OBSERVE_ONLY=1`

## Verify (read-only)

```bash
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/api/health
python3 -m json.tool …/user_data/hlm_worker/status.json | head -40
journalctl --user -u dashboard.service -n 30 --no-pager | rg autonomous
```

## Rollback

Restart prior code + remove P1HF-B drop-in; entry path remains frozen at `757911fd` tag unless explicitly changed.