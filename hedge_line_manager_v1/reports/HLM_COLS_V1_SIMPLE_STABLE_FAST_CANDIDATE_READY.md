# COLS V1 — SIMPLE / STABLE / FAST candidate ready

**Status:** `HLM_COLS_V1_SIMPLE_STABLE_FAST_CANDIDATE_READY`  
**Branch:** `feature/hlm-cols-v1-consolidated-chart-order-lines`  
**Scope freeze tag:** `HLM_COLS_V1_SIMPLIFIED_SCOPE_FROZEN`  
**Guards:** `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` (harness: `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`)  
**Production:** no restart, no merge, no live exchange writes; `HLM_HEDGE_STOP_NATIVE_AMEND` remains **OFF** by default in prod.

## Verification (four gates)

| # | Gate | Evidence |
|---|------|----------|
| 1 | Isolated hline persist + immediate assign | Harness `drawings/tool` + `drawings/event` + `hlm/hedge/assign` — 3× assign + extra hline (`cols_v1_simple_browser_e2e.mjs`) |
| 2 | Prepared hedge open + TP preview drags | `live/preview/prepare` + 3× `live/preview/drag` open + 3× TP drag (API) |
| 3 | Native `triggerPrice` amend (flag=1, fake OM) | One `/v5/order/amend`, same `orderId`, `cancel=0`, `create_posts=0`; `adapter=native_trigger_amend` |
| 4 | Full H1 regression bundle | **146 passed** (2026-12-04), same module list as `HLM_P1HLFH1_FULL_HEDGE_LIFECYCLE_REGRESSION_PASS.md` |

COLS slice: **7 passed** — `test_hlm_cols_v1_simple_verification_v1`, drawing persist map, native amend unit tests.

## Minimal fixes in this candidate

1. **Harness** — `set_drawing_tool`; deterministic `fetch_live_price_snapshot` for trigger preflight; fake OM `triggerPrice` amend stats.  
2. **E2E** — sequential extra hline; amend assertions; chart pane overlay in visible price range (`hedge_open_real` drag, REAL long-limit parity flags).  
3. **Test** — `test_native_hedge_flag_defaults_off` clears env flag under pytest.  
4. **E2E port** — default `3220` to avoid collision with P1HEGF browser harness on `3201`.

## Reference

REAL Long Limit chart drag pattern (`long_limit_prepared` / `hedge_open_real` movable kinds in `chart.js`); production entry amend path unchanged.

## Run commands

```bash
# COLS four-gate bundle
cd /path/to/repo && PYTHONPATH=dashboard/research_charts:.:dashboard \
  HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  python3 -m pytest dashboard/research_charts/tests/test_hlm_cols_v1_simple_verification_v1.py \
  dashboard/research_charts/tests/test_hlm_cols_v1_drawing_persist_map_v1.py \
  dashboard/research_charts/tests/test_hlm_cols_v1_native_hedge_amend_v1.py -q

# Full H1 regression (mandatory)
cd dashboard && PYTHONPATH=research_charts:.. HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  python3 -m pytest … # see HLM_P1HLFH1_FULL_HEDGE_LIFECYCLE_REGRESSION_PASS.md
```

## Out of scope (unchanged)

Native amend enable in production, architecture / SSOT framework, overlay scheduler, merge/restart/deploy.