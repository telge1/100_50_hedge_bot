# Correction 01 — deploy and rollback (operator-only)

**Precondition:** Explicit operator **production deployment** approval. **Do not** run until authorized.

## Proposed single-file deployment

Production path (sole authorized functional change):

`/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/workspace_session.py`

1. Confirm exchange flat and no pending REAL intents (operator).
2. Record running dashboard MainPID and current file SHA256:  
   `27b21b5ee27ab3ab6295891168869af3bd3208607e5c90b52c7c407e9bd47f97`
3. Copy candidate bytes **atomically** (example):

```bash
CKPT=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CORRECTION_01_PARTIAL_TP_OVERLAY_20261218
PROD_WS=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/workspace_session.py
cp -a "$CKPT/original/workspace_session.py" "${PROD_WS}.pre-correction01.backup"
cp -a "$CKPT/candidate/workspace_session.py" "$PROD_WS"
sha256sum "$PROD_WS"
# Expect: 0ad7bcddddfd73faee66f1ba4733653f3377de88b2901bbd3a47149d4a9cc5a2
```

4. Re-verify **only** post-deploy: `sha256sum` on deployed file matches candidate manifest.
5. **Dashboard restart** (when authorized): `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` — **not** part of this correction approval.
6. Browser/REAL verification of partial TP overlay + drag per operator checklist.

**Forbidden:** `git checkout`, `git reset`, broad tree restore in production directory.

## Rollback (byte-identical original)

```bash
CKPT=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CORRECTION_01_PARTIAL_TP_OVERLAY_20261218
PROD_WS=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/workspace_session.py
cp -a "$CKPT/original/workspace_session.py" "$PROD_WS"
sha256sum "$PROD_WS"
# Expect: 27b21b5ee27ab3ab6295891168869af3bd3208607e5c90b52c7c407e9bd47f97
cmp -s "$CKPT/original/workspace_session.py" "$PROD_WS" && echo ROLLBACK_OK
```

Restart dashboard when operator authorizes, same as deploy.

## Artifact locations

| Role | Path |
|------|------|
| Pre-change backup (byte-identical to frozen production) | `…/HLM_V2_CORRECTION_01_PARTIAL_TP_OVERLAY_20261218/original/workspace_session.py` |
| Verified candidate | `…/HLM_V2_CORRECTION_01_PARTIAL_TP_OVERLAY_20261218/candidate/workspace_session.py` |
| Unified diff | `…/manifests/approved_unified.diff` |