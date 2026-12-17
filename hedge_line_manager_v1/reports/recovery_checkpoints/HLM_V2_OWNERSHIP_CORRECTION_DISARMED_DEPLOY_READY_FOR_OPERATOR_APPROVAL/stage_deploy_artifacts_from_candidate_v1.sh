#!/usr/bin/env bash
# Materialize full six-path deploy_artifacts tree from immutable candidate Git objects.
set -euo pipefail
SHA="b935c510d08abda68e96502cb530d5087a410a6a"
TOKEN="hlm-v2-read-mutation-presentation-ownership-20261217"
WT="${HLM_V2_WORKTREE:-/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev}"
PROD="${HLM_PRODUCTION_ROOT:-/home/telgenbuescher/projects/spread_recovery_hedge_short_dev}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ART="$HERE/deploy_artifacts"
mkdir -p "$ART/dashboard/research_charts" "$ART/dashboard/static/js/research" "$ART/dashboard/templates"
for f in \
  dashboard/research_charts/hlm_live_service_v1.py \
  dashboard/research_charts/hlm_live_preview_sync_v1.py \
  dashboard/research_charts/hlm_live_setup_reset_state_v1.py \
  dashboard/static/js/research/hlm_hedge_manager_v1.js \
  dashboard/static/js/research/research_charts.js; do
  git -C "$WT" show "$SHA:$f" >"$ART/$f"
done
cp "$PROD/dashboard/templates/research_charts.html" "$ART/predeploy_production_template.html"
cp "$PROD/dashboard/templates/research_charts.html" "$ART/dashboard/templates/research_charts.html"
sed -i "s/v=hlm-v2-preview-mutation-correction-20261217/v=${TOKEN}/g" "$ART/dashboard/templates/research_charts.html"
{
  sha256sum \
    "$PROD/dashboard/research_charts/hlm_live_service_v1.py" \
    "$PROD/dashboard/research_charts/hlm_live_preview_sync_v1.py" \
    "$PROD/dashboard/research_charts/hlm_live_setup_reset_state_v1.py" \
    "$PROD/dashboard/static/js/research/hlm_hedge_manager_v1.js" \
    "$PROD/dashboard/static/js/research/research_charts.js" \
    "$PROD/dashboard/templates/research_charts.html" \
    | while read -r h p; do echo "$h  ${p#$PROD/}"; done
} >"$ART/deploy_runtime_predeploy.sha256"
(
  cd "$ART"
  sha256sum dashboard/research_charts/*.py dashboard/static/js/research/*.js dashboard/templates/research_charts.html \
    | while read -r h p; do echo "$h  $p"; done | sort -k2
) >"$ART/deploy_runtime.sha256"
echo "Staged under $ART — verify sha256sum -c deploy_runtime.sha256"