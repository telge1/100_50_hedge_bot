#!/usr/bin/env bash
# P1HF-L / P1HFL-D — read-only live audit tail (operator terminal). No exchange writes.
set -euo pipefail
ROOT="${HLM_PROJECT_ROOT:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev}"
AUDIT_GLOB="$ROOT/dashboard/research_charts/user_data/hlm_live_real_audit_v1/*_live_real_audit.jsonl"
echo "=== HLM P1HF-L live hedge audit monitor (READ-ONLY) ==="
echo "Journal: dashboard-user (hedge/p1hfg/worker_ingest/execution_fault)"
echo "JSONL: $AUDIT_GLOB"
echo "Worker status: $ROOT/dashboard/research_charts/user_data/hlm_worker/status.json"
echo "--- execution_fault (worker status) ---"
STATUS="$ROOT/dashboard/research_charts/user_data/hlm_worker/status.json"
if [ -f "$STATUS" ]; then
  python3 - <<'PY' "$STATUS" 2>/dev/null || true
import json, sys
p = sys.argv[1]
try:
    d = json.load(open(p))
except Exception:
    raise SystemExit(0)
fault = d.get("last_execution_fault")
if fault:
    print(json.dumps(fault, indent=2))
for sid, st in (d.get("setup_state") or {}).items():
    if isinstance(st, dict) and st.get("execution_fault"):
        print(f"# setup {sid}")
        print(json.dumps(st["execution_fault"], indent=2))
PY
fi
echo "--- tail journal (last 40 hedge-related) ---"
journalctl --user -u dashboard.service -n 200 --no-pager 2>/dev/null | rg -i 'p1hfg|hedge_|worker_ingest|main_long_open|hedge_open|line_submit|partial_tp|trading.stop|SHORT_WITHOUT_LONG|execution_fault|AttributeError' | tail -40 || true
echo "--- tail audit jsonl (hedge dispatch / ack / conditional / partial tp, last 20) ---"
for f in $AUDIT_GLOB; do
  [ -f "$f" ] || continue
  echo "# $f"
  rg -i 'hedge_open|line_submit|partial_tp|hedge_dispatch|conditional|autonomous_fill_timing|worker_ingest|execution_fault' "$f" 2>/dev/null | tail -20 || tail -15 "$f"
done