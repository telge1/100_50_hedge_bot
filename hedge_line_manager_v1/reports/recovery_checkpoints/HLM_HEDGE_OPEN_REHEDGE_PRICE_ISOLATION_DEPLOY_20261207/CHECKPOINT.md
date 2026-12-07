# HLM hedge open / re-hedge price isolation — production deploy 20261207

**Code (deployed):** `8b932585`  
**Prior MainPID:** `3185124` → **Post:** `3285076`  
**Exchange writes (preflight/deploy):** **0**

## Regression — PASS

**249 passed**, **13 deselected** — `files/regression_full_bundle.txt`

## Preflight — PASS

`files/exchange_readonly_snapshot_post.json`  
`files/state_backup/` + `files/sha/backup_sha256.json`

## Activation

- Canonical `dashboard.service` restart (template + pane chart busters)
- HLM env unchanged (`pre_post_hlm_env.diff` empty)

## Post-deploy — PASS

- Health **200** — `post_restart_health_code.txt`
- PID **3285076** — `post_restart_listen_3000.txt`
- Template busters — `post_restart_template_cache_buster.txt`
- Pane chart buster — `post_restart_pane_chart_cache_buster.txt`
- Served assets — `post_restart_manager_asset_hits.txt`, `post_restart_chart_asset_hits.txt`, `post_restart_research_charts_close25_hits.txt`

**Tag (remote):** `stable-hlm-hedge-price-isolation-deployed-ready-20261207` → **`8b932585`**

**Preserved:** `stable-hlm-hedge-close-25-drag-recovery-deployed-ready-20261206`, `stable-hlm-baseline-restoration-deployed-ready-20261206`, baseline lifecycle tags.

## Operator

No production drawing mutations, RESET, PREPARE, or START REAL by Cursor.