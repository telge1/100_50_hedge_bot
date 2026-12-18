# DEV vs frozen production — alignment analysis (read-only)

**Manifest:** 1039 paths; **1038** byte-identical prod=backup; **1** absent shim on prod.  
**DEV comparison:** 992 identical · 42 differ · 4 missing in DEV (present on prod).

Full TSV: `CANONICAL_DEV_VS_FROZEN_PROD.tsv`

## Classification summary

| Class | Count | Alignment |
|-------|------:|-----------|
| Runtime application | 13 DIFF + 4 DEV_MISSING | Copy/add from production (Plan A/B) |
| Test | 27 DIFF | Copy from production (Plan D); run regressions |
| Dev script / harness | 4 DIFF | Copy (Plan C) |
| Absent shim (manifest only) | 1 | No action on prod |

## Runtime files — difference summary

### `dashboard/research_charts/api.py`

| | SHA256 |
|---|--------|
| Production | `8bd4dc1a…` |
| DEV | `710bfb4c…` |

DEV has observability bootstrap, `hlm_v2_chart_line_dashboard_integration` in template context, private-ws ensure route, readiness snapshot. Production stripped (~51 lines). **Runtime relevance:** high (HTML V2 flag, WS readiness). **Action:** copy production → dev. **Risk:** dev loses GOLDEN extras until separate approved restoration.

### `hlm_hedge_service_v1.py`

Production removed `attach_live_setup_reset_authority` on three REAL status paths. **Relevance:** RESET SETUP panel authority. **Action:** copy prod → dev.

### `hlm_live_preview_drag_v1.py`

Production uses `dynamic_exits_armed` / `setup_completed` gate vs DEV `initial_long_tp_operator_ownership_active`. **Relevance:** initial long TP drag during REAL. **Action:** copy prod → dev. **Risk:** tg10 partial TP/RH issues live on prod — alignment intentional per operator.

### `hlm_reconciliation_runtime_shim_v1.py`

DEV registers `cancel_all_setup_orders_real` port; production omits. **Relevance:** flat-release cancel path coupling. **Action:** copy prod → dev.

### `flat_position_lifecycle.py`

DEV adds `_cancel_owned_setup_orders_before_flat_release` and pre-release cancel when `open_orders_remain` + authoritative flat. Production (TG5) lacks DEV cancel block. **Relevance:** false flat / tg10. **Action:** copy prod → dev (operator baseline = prod TG5).

### Other runtime DIFF (bind/exec/transfer/CSS/JS)

- `hlm_hedge_execution_v1.py`, `hlm_live_close_rest_bind_v1.py`, `hlm_live_close_rest_execution_v1.py`, `hlm_live_initial_long_tp_operator_amend_v1.py`, `hlm_live_transfer_v1.py` — byte diverge; copy prod → dev after line-level review in approval gate.
- `research.css`, `hlm_execution_trace_client_v1.js`, `hlm_live_chart_sync_logic_v1.js` — chart/trace UX; copy prod → dev.

### DEV_MISSING (on production)

| File | Prod SHA256 | Runtime relevance |
|------|-------------|-------------------|
| `hlm_live_close_rest_manual_drag_v1.py` | `de1b197d…` | Close-rest drag path |
| `hlm_live_close_rest_projection_v1.py` | `55723810…` | Close-rest chart projection |
| `hlm_prepared_local_drawing_mutation_v1.py` | `42fb0570…` | Prepared drawing mutations |
| `mc8a_btc_scope_v1.py` | `e109a75f…` | BTC scope — verify import graph |

**Action:** add from production.

## Tests (27 files)

All differ; production bytes reflect TG5/runtime-verified harness expectations. **Action:** copy prod → dev collectively; run `dashboard/research_charts/tests/test_hlm_*` subset before full suite. **Risk:** may conflict with `tests/hlm_v2` modular tests — run both buckets.

## DEV-only outside manifest

No additional `hlm_*.py` at `dashboard/research_charts/` top level beyond the four missing-on-DEV (prod has them). Modular `src/hlm/**` on DEV is **expected** divergence until selective prod alignment (only `flat_position_lifecycle.py` in closure).

## Operator decisions deferred

- Whether to add `dash_path_shim_v1.js` to production manifest closure.
- Whether any DEV-only `tests/hlm_v2` or architecture files should remain ahead of prod after alignment.
- GOLDEN `api.py` restoration (explicitly out of scope).