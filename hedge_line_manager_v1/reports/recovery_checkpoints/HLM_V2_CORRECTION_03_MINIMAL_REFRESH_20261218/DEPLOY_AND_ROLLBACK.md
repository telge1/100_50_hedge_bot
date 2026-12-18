# Correction 03 — deploy and rollback (operator-only)

## Deploy (single file)

```bash
CKPT=/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CORRECTION_03_MINIMAL_REFRESH_20261218
PROD=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/static/js/research/hlm_hedge_manager_v1.js
cp -a "$PROD" "${PROD}.pre-correction03.backup"
cp -a "$CKPT/candidate/hlm_hedge_manager_v1.js" "$PROD"
sha256sum "$PROD"
# Expect: d953cc4d3533cb6ad584e29392516ceda02aed8a2913ff6b765565b5c0056c6d
cmp -s "$CKPT/candidate/hlm_hedge_manager_v1.js" "$PROD" && echo DEPLOY_OK
```

Restart dashboard when authorized (`systemctl --user restart dashboard.service`).

## Rollback

```bash
CKPT=.../HLM_V2_CORRECTION_03_MINIMAL_REFRESH_20261218
PROD=.../hlm_hedge_manager_v1.js
cp -a "$CKPT/original/hlm_hedge_manager_v1.js" "$PROD"
sha256sum "$PROD"
# Expect: 9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44
cmp -s "$CKPT/original/hlm_hedge_manager_v1.js" "$PROD" && echo ROLLBACK_OK
```

**Note:** Deploy C01/C02 separately per their checkpoints when operator authorizes cumulative chart fixes.