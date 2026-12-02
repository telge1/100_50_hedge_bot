#!/bin/bash
# Production Port 3000: canonical systemd restart (POOL-RECOVERY-P5B).
# Do not use bare nohup — pool batch flags live in dashboard.service + drop-ins.
set -euo pipefail
systemctl --user daemon-reload 2>/dev/null || true
systemctl --user restart dashboard.service
sleep 4
systemctl --user is-active dashboard.service
ss -ltnp | rg ':3000' || true
curl -sS -o /dev/null -w 'health=%{http_code}\n' http://127.0.0.1:3000/api/health