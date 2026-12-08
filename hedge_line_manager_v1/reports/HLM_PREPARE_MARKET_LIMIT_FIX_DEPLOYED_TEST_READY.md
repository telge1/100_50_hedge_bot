# HLM_PREPARE_MARKET_LIMIT_FIX_DEPLOYED_TEST_READY

Deployed **`ae71cd88`** — PREPARE LONG Market/Limit validation + trading-panel limit price visibility.

- **MainPID:** 3571874 → **3577283** (canonical `systemctl --user restart dashboard.service`)
- **Regression:** 421 passed (`-u HLM_TRADE_COORDINATOR_ENFORCEMENT`)
- **Exchange:** 0/0 flat, **0** open orders pre/post
- **Worker:** online, private WS connected/authenticated, ledger **{}** on flat session

Checkpoint: `recovery_checkpoints/HLM_PREPARE_MARKET_LIMIT_FIX_DEPLOY_20261208/`

Rollback: `2e5fdf54` · Tag: `HLM_PREPARE_MARKET_LIMIT_FIX_DEPLOYED_TEST_READY`