# Close Rest signed_v2 prepare stamp — DISARMED production deploy (2026-12-13)

**Status:** `HLM_CLOSE_REST_SIGNED_V2_PREPARE_STAMP_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST`

**Candidate:** `729ced44a35753a78fa851fe8b9f8d3b98d10484`

**Parent UI freeze:** `HLM_TRADING_BOX_2X2_UI_PERSONALLY_VERIFIED_20261213` → `b066ab34`

## Authorized Python delta (3 modules)

| File | SHA-256 |
|------|---------|
| `hlm_live_preview_sync_v1.py` | `d3cd3500ea38555eb9edd661d531a20b486730e348d54ba2a3212875ef09dff4` |
| `hlm_live_setup_reset_state_v1.py` | `35f54cd69d36a18e1c3f701b51adb7af40a89e95164105306885fbd3efe245e2` |
| `hlm_safe_reset_setup_v1.py` | *(see manifest — third module)* |

Manifest: `deploy_runtime_production.sha256`

## Operator 0.9 path verification

`post_deploy/evidence/operator_09_persist_path_verify.json` — `apply_prepare_strategy_to_preview` + `save_preview` on production user_data:

- `close_rest_offset_pct_semantics: signed_v2`
- trigger `0.04849` @ hedge open line
- `action_lines_unchanged: true`

## Lineage

Only the 3 deployed Python modules changed vs UI personal-verify cumulative manifest (`cumulative_lineage_diff.txt`).

**No JS/HTML/CSS/pool changes.**

**MainPID at byte-deploy:** 1164514 (no restart for Python byte-deploy).