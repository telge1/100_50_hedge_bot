# Correction 02 — deploy and rollback (operator-only)

**Precondition:** Explicit operator **production deployment** approval. **Do not** run until authorized.

## Proposed single-file deployment

Production path (sole authorized functional change):

`/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/static/js/research/research_charts.js`

Canonical candidate bytes (deploy from workspace checkpoint):

`/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CORRECTION_02_DRAG_COMPLETION_20261218/candidate/research_charts.js`

1. Confirm exchange flat and no pending REAL intents (operator).
2. Record running dashboard MainPID and current file SHA256:  
   `42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94`
3. Copy candidate bytes **atomically** (example):

```bash
CKPT=/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CORRECTION_02_DRAG_COMPLETION_20261218
PROD_RC=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/static/js/research/research_charts.js
cp -a "$PROD_RC" "${PROD_RC}.pre-correction02.backup"
cp -a "$CKPT/candidate/research_charts.js" "$PROD_RC"
chmod 664 "$PROD_RC"
sha256sum "$PROD_RC"
# Expect: e12a754f32866bcac5bd4835418b159dc3a8e55fe056253a19d100e222f1e56c
```

4. Re-verify deployed file `cmp` against `$CKPT/candidate/research_charts.js`.
5. **Dashboard restart** (when authorized): `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` — required for browser to load new JS (cache tokens may also need operator-approved bump).
6. Browser verification: uncertain hedge-open amend clears drag BUSY/lock; overlay authority still shows reconcile/uncertain; successful and terminal-failed amends unchanged.

**Forbidden:** `git checkout`, `git reset`, broad tree restore in production directory.

## Rollback (byte-identical original)

```bash
CKPT=/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CORRECTION_02_DRAG_COMPLETION_20261218
PROD_RC=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/static/js/research/research_charts.js
cp -a "$CKPT/original/research_charts.js" "$PROD_RC"
chmod 664 "$PROD_RC"
sha256sum "$PROD_RC"
# Expect: 42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94
cmp -s "$CKPT/original/research_charts.js" "$PROD_RC" && echo ROLLBACK_OK
```

Restart dashboard when operator authorizes, same as deploy.

## Recovery preservation (remote)

Suggested operator sequence on canonical dev branch (not executed in this assignment):

```bash
cd /home/telgenbuescher/git_worktrees/hlm-modular-v2-dev
python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"
git add hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CORRECTION_02_DRAG_COMPLETION_20261218/
# commit + unique recovery tag + push origin — operator authorization required
```