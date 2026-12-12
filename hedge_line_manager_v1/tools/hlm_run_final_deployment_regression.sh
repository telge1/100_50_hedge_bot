#!/usr/bin/env bash
# Final deployment candidate regression — records git HEAD in evidence (no production writes).
set -uo pipefail
CANONICAL_WT="${HLM_CANONICAL_WORKTREE:-/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev}"
ROOT="${1:-${CANONICAL_WT}}"
STAMP="${2:-FINAL_DEPLOY_BLOCKER_RESOLUTION}"
OUT_DIR="${ROOT}/hedge_line_manager_v1/reports/recovery_checkpoints/${STAMP}"
mkdir -p "$OUT_DIR"
PREFLIGHT_PY="${ROOT}/hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py"
if [[ -f "${PREFLIGHT_PY}" ]]; then
  python3 "${PREFLIGHT_PY}" dev --root "${ROOT}" || {
    echo "HLM deployment regression blocked: run from canonical worktree ${CANONICAL_WT} on feature/hlm-unified-direction-integration-v1"
    exit 1
  }
  HEAD="$(git -C "$ROOT" rev-parse HEAD)"
  DEPLOY_PF="${ROOT}/hedge_line_manager_v1/tools/hlm_canonical_deployment_preflight_v1.py"
  if [[ -f "${DEPLOY_PF}" ]]; then
    python3 "${DEPLOY_PF}" --mode inspect --source-root "${ROOT}" --candidate-sha "${HEAD}" \
      ${HLM_DEPLOY_AUTHORIZED_SHA:+--authorized-sha "$HLM_DEPLOY_AUTHORIZED_SHA"} \
      ${HLM_DEPLOY_CHECKPOINT:+--checkpoint "$HLM_DEPLOY_CHECKPOINT"} \
      ${HLM_DEPLOY_MANIFEST_SHA256:+--manifest-sha256 "$HLM_DEPLOY_MANIFEST_SHA256"} || exit 1
  fi
else
  HEAD="$(git -C "$ROOT" rev-parse HEAD)"
fi
DATE="$(date -u +%Y-%m-%dT%H:%MZ)"
PY="${ROOT}/.venv/bin/python"
if [ ! -x "$PY" ]; then PY="${ROOT}/dashboard/.venv_test/bin/python3"; fi
POOLS="${POOLS_OB_DELTA_BOT_ROOT:-$(dirname "$ROOT")/pools+ob+delta_bot}"
export PYTHONPATH="${ROOT}/dashboard:${ROOT}:${POOLS}"
export HLM_FORBID_LIVE_EXCHANGE_WRITES=1
export HLM_TEST_ALLOW_EXCHANGE_MOCK=1
export HLM_TRADE_COORDINATOR_ENFORCEMENT=1
export HLM_AUDIT_READ_ONLY=1

manifest="${OUT_DIR}/REGRESSION_MANIFEST.txt"
{
  echo "=== HLM final deployment regression ==="
  echo "HEAD=${HEAD}"
  echo "DATE=${DATE}"
  echo "ROOT=${ROOT}"
} | tee "$manifest"

run_pytest() {
  local label="$1"
  shift
  local outfile="${OUT_DIR}/${label}.txt"
  {
    echo "HEAD=${HEAD}"
    echo "DATE=${DATE}"
    echo "LABEL=${label}"
    echo "---"
    cd "${ROOT}/dashboard" || exit 1
    "$PY" -m pytest -q --tb=line "$@"
  } 2>&1 | tee "$outfile"
  return "${PIPESTATUS[0]}"
}

echo "HEAD=${HEAD}" > "${OUT_DIR}/git_head.txt"
git -C "$ROOT" status -sb > "${OUT_DIR}/git_status.txt" || true

env -u HLM_TRADE_COORDINATOR_ENFORCEMENT \
  "${ROOT}/hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh" "$ROOT" "${STAMP}" "${OUT_DIR}/CANONICAL_REGRESSION_BUNDLE.txt" || true

FAIL=0

run_pytest "P0_P2_SEPARATION" \
  research_charts/tests/test_hlm_separation_p0_real_prepare_independent_v1.py \
  research_charts/tests/test_hlm_separation_p1_drawing_ownership_v1.py \
  research_charts/tests/test_hlm_separation_p2_active_real_sync_isolation_v1.py \
  || FAIL=1

run_pytest "P3_SEPARATION" \
  research_charts/tests/test_hlm_separation_p3_canonical_real_exit_overlays_v1.py \
  || FAIL=1

run_pytest "P3A_SEPARATION" \
  research_charts/tests/test_hlm_separation_p3a_remaining_chart_defects_v1.py \
  || FAIL=1

run_pytest "P4_P5_SEPARATION" \
  research_charts/tests/test_hlm_separation_p4_productive_sim_real_ui_v1.py \
  research_charts/tests/test_hlm_separation_p5_canonical_dual_price_status_v1.py \
  || FAIL=1

run_pytest "P6A" \
  research_charts/tests/test_hlm_separation_p6_productive_browser_fake_exchange_v1.py \
  || FAIL=1

run_pytest "P6B_BROWSER" \
  research_charts/tests/test_hlm_separation_p6b_original_dashboard_browser_v1.py \
  || FAIL=1

run_pytest "P6C_BROWSER" \
  research_charts/tests/test_hlm_separation_p6c_authoritative_real_price_browser_v1.py \
  || FAIL=1

run_pytest "P6D_BROWSER" \
  research_charts/tests/test_hlm_separation_p6d_productive_pointer_browser_v1.py \
  || FAIL=1

run_pytest "P6E_API" \
  research_charts/tests/test_hlm_separation_p6e_complete_trade_lifecycle_v1.py \
  research_charts/tests/test_hlm_separation_p6e_remaining_acceptance_gates_v1.py \
  research_charts/tests/test_hlm_separation_p6e_race_regression_gate_v1.py \
  || FAIL=1

run_pytest "P6E_BROWSER_S6_PRODUCTIVE" \
  research_charts/tests/test_hlm_separation_p6e_same_process_consecutive_productive_browser_v1.py \
  research_charts/tests/test_hlm_separation_p6e_same_process_and_sim_isolation_browser_v1.py \
  research_charts/tests/test_hlm_separation_p6e_full_acceptance_browser_v1.py \
  || FAIL=1

run_pytest "COORDINATOR_ENFORCEMENT" \
  research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py \
  || FAIL=1

echo "MANIFEST_FAIL=${FAIL}" >> "$manifest"
exit "$FAIL"