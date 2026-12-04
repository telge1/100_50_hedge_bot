#!/usr/bin/env bash
# P1HF-L — read-only live audit tail (operator terminal). No exchange writes.
set -euo pipefail
ROOT="${HLM_PROJECT_ROOT:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev}"
AUDIT_GLOB="$ROOT/dashboard/research_charts/user_data/hlm_live_real_exec_v1/*_live_real_audit.jsonl"
echo "=== HLM P1HF-L live hedge audit monitor (READ-ONLY) ==="
echo "Journal: dashboard-user (hedge/p1hfg/worker_ingest)"
echo "JSONL: $AUDIT_GLOB"
echo "--- tail journal (last 40 hedge-related) ---"
journalctl --user -u dashboard.service -n 200 --no-pager 2>/dev/null | rg -i 'p1hfg|hedge_|worker_ingest|main_long_open|partial_tp|trading.stop|SHORT_WITHOUT_LONG' | tail -40 || true
echo "--- tail audit jsonl (last 15) ---"
for f in $AUDIT_GLOB; do
  [ -f "$f" ] || continue
  echo "# $f"
  tail -15 "$f"
done