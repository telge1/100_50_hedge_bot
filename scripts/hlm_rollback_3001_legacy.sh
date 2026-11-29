#!/usr/bin/env bash
# Rollback Developer Dashboard on :3001 to legacy spread_hlm_dev (9221d859 worktree).
set -euo pipefail
LEGACY_ROOT="${HLM_LEGACY_ROOT:-/home/telgenbuescher/projects/spread_hlm_dev}"
LEGACY_ENV="${HLM_LEGACY_ENV_FILE:-$LEGACY_ROOT/dashboard/.env.hlm_dev}"
kill "$(pgrep -f 'spread_hlm_rebuild_dev/dashboard.*app.py' || true)" 2>/dev/null || true
sleep 2
HLM_DEV_ENV_FILE="$LEGACY_ENV" nohup "$LEGACY_ROOT/scripts/run_hlm_dev_dashboard.sh" >> /tmp/hlm_dev_3001_legacy.log 2>&1 &
echo "Legacy dev restarted from $LEGACY_ROOT (port from .env.hlm_dev)"