# HLM_HEDGE_GENERATION_FIX_DEPLOYED_TEST_READY

- **Candidate:** `a2c1f925` — valid `HEDGE_OPEN_50` fills are no longer rejected via `stale_entry_link_generation` when entry link is `g37` and hedge link is the static compact `h:bb600d70:929d07d9`.
- **Regression:** **423 passed** (canonical bundle, `-u HLM_TRADE_COORDINATOR_ENFORCEMENT`); enforcement-ON REAL-shaped + delayed-hedge tests green.
- **MainPID:** 3577283 → **3586339** (canonical `systemctl --user restart dashboard.service`).
- **Preflight/post:** exchange **0/0**, **0** orders, `preflight_ok: true`, FULL trace + coordinator enforcement unchanged.

Checkpoint: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_HEDGE_GENERATION_FIX_DEPLOY_20261208/`