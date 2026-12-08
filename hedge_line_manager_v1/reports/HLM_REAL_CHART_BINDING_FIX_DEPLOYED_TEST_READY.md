# HLM REAL chart binding fix — deployed

- **Commit:** `ff82d83f` (replaces production `a2c1f925`)
- **Regression:** **427 passed** (canonical bundle + 4 chart-binding tests, coordinator enforcement **unset** in bundle env)
- **MainPID:** 3586339 → **3595829** (`systemctl --user restart dashboard.service`)
- **Preflight/post:** exchange **0/0**, **0** orders, `preflight_ok: true`, FULL trace + coordinator enforcement unchanged
- **Checkpoint:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_REAL_CHART_BINDING_FIX_DEPLOY_20261208/`
- **Tag:** `HLM_REAL_CHART_BINDING_FIX_DEPLOYED_TEST_READY`

Live orange/violet drag on chart requires the next manual REAL TG cycle (flat session at deploy; no automated orders during deploy).