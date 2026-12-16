#!/usr/bin/env bash
# Mandatory V2 legacy regression gates (Phase 3a.4 invocation — 62 + 62 + 49).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PY="${HLM_REGRESSION_PYTHON:-python3}"
POOLS="${POOLS_OB_DELTA_BOT_ROOT:-/home/telgenbuescher/projects/pools+ob+delta_bot}"
export POOLS_OB_DELTA_BOT_ROOT="$POOLS"
export HLM_DEV_POOLS_ROOT="${HLM_DEV_POOLS_ROOT:-$POOLS}"
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1
export HLM_TEST_ALLOW_EXCHANGE_MOCK=1
export HLM_TRADE_COORDINATOR_ENFORCEMENT=1
export HLM_AUDIT_READ_ONLY=1
# Keep REAL session writes under pytest tmp_path, not production runtime dirs.
unset HLM_LIVE_REAL_EXEC_DATA_DIR

MODS=(
  research_charts/tests/test_hlm_prepare_entry_qty_sync_v1.py
  research_charts/tests/test_hlm_verified_hedge_create_path_restored_v1.py
  research_charts/tests/test_hlm_auto_v2_matrix_v1.py
  research_charts/tests/test_hlm_p5a_combined_be_v1.py
  research_charts/tests/test_hlm_close_rest_offset_v1.py
  research_charts/tests/test_hlm_dynamic_rehedge_v1.py
)
GATE49=(
  research_charts/tests/test_hlm_live_p3_v1.py
  research_charts/tests/test_hlm_p1hc_entry_only_preparation_v1.py
  research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py
  research_charts/tests/test_hlm_partial_tp_reuse_v1.py
  research_charts/tests/test_hlm_tg21_lifecycle_accounting_gate_v1.py
  research_charts/tests/test_hlm_worker_hedge_entry_link_generation_v1.py
)

cd "$ROOT/dashboard"
echo "### Legacy 62 + 49 (src on PYTHONPATH)"
export PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT:$POOLS"
"$PY" -m pytest -q --tb=line "${MODS[@]}" "${GATE49[@]}"
echo "### Legacy 62 (no src on PYTHONPATH)"
export PYTHONPATH="$ROOT/dashboard:$ROOT:$POOLS"
"$PY" -m pytest -q --tb=line "${MODS[@]}"
echo "### Legacy 49-case (explicit)"
export PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT:$POOLS"
"$PY" -m pytest -q --tb=line "${GATE49[@]}"
echo "HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS"