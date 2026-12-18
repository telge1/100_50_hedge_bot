# Single codebase alignment plan (not executed)

**Direction:** frozen production → existing canonical DEV worktree only.

## Preconditions (operator approval required)

1. Recovery tag on current DEV HEAD before any copy.
2. Production re-verify: `hlm_v2_frozen_baseline_recovery_v1.py --json` → 1038 OK.
3. No production or systemd changes during alignment.

## Phase A — Runtime application source (copy prod → dev)

| # | Path | Action | Risk |
|---|------|--------|------|
| A1 | `dashboard/research_charts/api.py` | Copy from production | Router/bootstrap delta |
| A2 | `dashboard/research_charts/hlm_hedge_execution_v1.py` | Copy | Hedge execution |
| A3 | `dashboard/research_charts/hlm_hedge_service_v1.py` | Copy | RESET authority fields |
| A4 | `dashboard/research_charts/hlm_live_close_rest_bind_v1.py` | Copy | Close rest bind |
| A5 | `dashboard/research_charts/hlm_live_close_rest_execution_v1.py` | Copy | Close rest exec |
| A6 | `dashboard/research_charts/hlm_live_initial_long_tp_operator_amend_v1.py` | Copy | Initial TP amend |
| A7 | `dashboard/research_charts/hlm_live_preview_drag_v1.py` | Copy | Chart drag / REAL |
| A8 | `dashboard/research_charts/hlm_live_transfer_v1.py` | Copy | Live transfer |
| A9 | `dashboard/research_charts/hlm_reconciliation_runtime_shim_v1.py` | Copy | Reconciliation ports |
| A10 | `dashboard/static/css/research.css` | Copy | Chart UI |
| A11 | `dashboard/static/js/research/hlm_execution_trace_client_v1.js` | Copy | Trace client |
| A12 | `dashboard/static/js/research/hlm_live_chart_sync_logic_v1.js` | Copy | Chart sync |
| A13 | `src/hlm/reconciliation/flat_position_lifecycle.py` | Copy | Flat reconcile (TG5 prod) |

## Phase B — Production-present modules missing in DEV (add)

| # | Path | Action | Risk |
|---|------|--------|------|
| B1 | `dashboard/research_charts/hlm_live_close_rest_manual_drag_v1.py` | Add from production | Close-rest drag |
| B2 | `dashboard/research_charts/hlm_live_close_rest_projection_v1.py` | Add from production | Close-rest projection |
| B3 | `dashboard/research_charts/hlm_prepared_local_drawing_mutation_v1.py` | Add from production | Drawing mutation |
| B4 | `dashboard/research_charts/mc8a_btc_scope_v1.py` | Add from production | Scope helper — verify callers |

**Shim:** `dashboard/static/js/research/dash_path_shim_v1.js` — **not** on production; **do not add** unless operator requires manifest parity.

## Phase C — Test harness scripts (copy for parity)

All under `dashboard/research_charts/scripts/`:

- `hlm_cols_v1_simple_browser_harness_v1.py`
- `hlm_p5_fake_exchange_v1.py`
- `hlm_p5_production_chart_failure_harness_v1.py`
- `hlm_realtime_drag_price_display_browser_harness_v1.py`

## Phase D — Tests (copy prod → dev, run suite)

27 files under `dashboard/research_charts/tests/test_hlm_*.py` listed in `CANONICAL_DEV_VS_FROZEN_PROD.tsv` (lines 18–42). **Preserve** tests that exist only on DEV if they cover modular V2 architecture — operator decision per file.

## Phase E — Explicitly preserve (no overwrite from prod)

- `src/hlm/**` except `flat_position_lifecycle.py` (modular packages, architecture tests)
- `.githooks/`, `hedge_line_manager_v1/tools/hlm_canonical_*`, preflight scripts
- `docs/hlm_v2/**`, `tests/hlm_v2/**`
- Recovery checkpoints and this freeze documentation
- `Master_Prompt.md`, AGENTS.md, `.cursor/rules/`

## Phase F — Verification after alignment

1. `sha256sum` all 1038 manifest paths on DEV vs production → must match.
2. `python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev`
3. `tests/hlm_v2/` + `dashboard/research_charts/tests/test_hlm_*.py` (focused REAL/chart subset first).
4. Document remaining DEV-only files outside manifest (if any) in checkpoint update.

## File operation count (summary)

| Operation | Count |
|-----------|------:|
| Runtime copy | 13 |
| Runtime add | 4 |
| Script copy | 4 |
| Test copy | 27 |
| **Total prod→dev file ops** | **48** |
| Identical (no op) | 992 |

**Do not restore GOLDEN `api.py` (`710bfb4c…`) in this plan — operator deferred.**