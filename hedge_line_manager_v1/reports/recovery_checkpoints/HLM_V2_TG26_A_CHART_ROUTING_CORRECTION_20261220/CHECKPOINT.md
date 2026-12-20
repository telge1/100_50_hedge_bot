# HLM V2 TG26-A — Chart routing root-cause correction

**Assignment:** TG26-A ROOT CAUSE CORRECTION (CONTROLLED)  
**Baseline:** `00a2a665`  
**Pre-change recovery tag:** `recovery-pre-hlm-tg26-a-chart-routing-20261220T1107Z` → `00a2a665`  
**Production deploy:** not authorized  

## Corrections

1. **Initial LONG TP chart assign** — `merge_drawing_assign_into_preview` / `real_chart_assign` bind `preview.chart_line_unified` (`hedge_action`, `drawing_id`, `trigger_price_exchange`) and return `chart_line_unified` on assign API response.
2. **BE LONG TP / SHORT SL** — independent trading drag roles (`long_tp`, `short_sl`) in iframe + hedge manager; `drag_handler` on BE exit overlays; parent `real_exit_drag` exit-branch + `hlmHandleRealExitLegDrag` (order-line outcome pattern).

## Verification (automated)

```bash
export PYTHONPATH="$PWD/dashboard:$PWD"
python3 -m pytest \
  dashboard/research_charts/tests/test_hlm_tg26_a_chart_routing_correction_v1.py \
  dashboard/research_charts/tests/test_hlm_tg22_chart_authority_restoration_v1.py \
  dashboard/research_charts/tests/test_hlm_p1d_unified_line_lifecycle_v1.py \
  -q
```

## Rollback

```bash
git checkout recovery-pre-hlm-tg26-a-chart-routing-20261220T1107Z
```