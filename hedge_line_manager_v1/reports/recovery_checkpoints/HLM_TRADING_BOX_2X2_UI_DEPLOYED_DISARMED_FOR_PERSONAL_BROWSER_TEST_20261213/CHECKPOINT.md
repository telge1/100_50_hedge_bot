# HLM Trading Box 2x2 UI — DISARMED production static deploy (2026-12-13)

**Limited status:** `HLM_TRADING_BOX_2X2_UI_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Immutable candidate:** `b066ab34f07feeb10d498b8a4d99d096b8897361`

**Preserved personal verify baseline (unchanged):** `HLM_LINE_MANAGEMENT_STALE_REVISION_GUARD_PERSONALLY_VERIFIED_20261213` → `263e6f3b7cd26bbc97dd46ae2a6146080d003e62`

**Scope:** Trading Box four hedge-line cards — 2×2 grid layout and themed `research.css` only. No Python, no JavaScript module bytes, no trading logic.

| MainPID | Role |
|---------|------|
| Pre / Post | **1164514** (unchanged — static byte-deploy only; no `dashboard.service` restart) |

## Authorized runtime delta (2 files)

Manifest: `deploy_runtime_production.sha256`

| File | SHA-256 |
|------|---------|
| `dashboard/templates/research_charts.html` | `093ecb49159d228bfaadea5703e8c654da0997eb76fa2fa78d9d4ede46bbd830` |
| `dashboard/static/css/research.css` | `bbeb4d5a34e9c965350fd4bd347eac1cc48a8b94efc3981e6bf9aaa0dc195739` |

**HLM JavaScript cache tokens unchanged:**

- `research_charts.js?v=hlm-close-rest-drag-epoch-fix-20261213`
- `hlm_hedge_manager_v1.js?v=hlm-stale-revision-render-guard-20261213`

**CSS cache token (new):** `research.css?v=hlm-trading-box-cards-2x2-20261213`

## Frozen lineage verification

Among **24** paths in `HLM_LINE_MANAGEMENT_STALE_REVISION_GUARD_PERSONALLY_VERIFIED_20261213/deploy_runtime_production_cumulative_lineage.sha256`, only `research_charts.html` hash changed post-deploy (`cumulative_lineage_diff.txt`). All **21 Python** modules + both **HLM JS** files byte-identical.

Pool JS (`protected_pool_*`) unchanged. Pool-related CSS rules unchanged (`pool_css_rules_diff.txt` empty).

## Deployment guard

`post_deploy/evidence/byte_deploy_preflight_production.txt` — must be **PASS**

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-trading-box-2x2-ui-production-deploy-disarmed-20261213T1540Z` | Pre-byte-deploy (`6b3e725a`; `pre_deploy/runtime_backup/`) |
| `HLM_TRADING_BOX_2X2_UI_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | Post-deploy DISARMED personal browser test authorization (limited) |

## Automated tests

`post_deploy/evidence/trading_panel_ui_tests.txt` — `test_hlm_trading_panel_ui_redesign_v1.py` (12 passed)

## Limitations

Not personal browser verified. Not REAL authorization. Operator hard refresh required for new `research.css` cache token. Production remains DISARMED.