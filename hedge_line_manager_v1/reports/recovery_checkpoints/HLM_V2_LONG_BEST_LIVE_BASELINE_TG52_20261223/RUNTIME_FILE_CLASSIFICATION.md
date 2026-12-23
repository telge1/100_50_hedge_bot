# Runtime file classification (TG52 full-runtime amendment)

## Excluded from `full_executable_production_runtime.sha256` (test artifacts)

Not referenced by `dashboard/templates/research_charts.html` or `dashboard/static/research_trp/pane.html`:

- `dashboard/static/js/research/test_mc4n_multicoin_caps_isolation_v1.js`
- `dashboard/static/js/research/test_mc4q_b_doge_1h_on_demand_bounds_v1.js`
- `dashboard/static/js/research/test_mc_pool_p4b4_bounds_safety_v1.js`
- `dashboard/static/js/research/test_mc_pool_p4b_cache_lifecycle_v1.js`

## Template reference absent on production disk (HTTP 404 at inventory)

- `dashboard/static/js/research/dash_path_shim_v1.js` — referenced in template/pane; **not present** on production tree or recovery tags through `bec3a1b3`; production chart loads without committed shim bytes.

## Included pool/chart JS (template-linked, on disk)

Eleven `mc4v`/`mc5*`/`mc6a` modules plus `mc_load_diag_bridge_v1.js` are in the full manifest (see `research_charts.html` script tags).