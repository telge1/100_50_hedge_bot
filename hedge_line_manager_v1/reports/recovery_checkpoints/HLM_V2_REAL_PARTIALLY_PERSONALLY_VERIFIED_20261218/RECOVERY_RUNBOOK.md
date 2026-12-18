# F4 — Fast recovery runbook (frozen baseline 2026-12-18)

## Frozen identifiers

| Item | Value |
|------|--------|
| Source payload | `/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z` |
| Config freeze | `/home/telgenbuescher/backups/hlm-v2-real-partially-verified-freeze-20261218T092510Z` |
| Utility | `hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py` |
| Proposed tag | `HLM_V2_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |

## 1. Identify

```bash
python3 hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py --json
```

Expect `production_verify.ok == 1038`, `mismatches == 0`.

## 2. Verify manifests

```bash
BK=/home/telgenbuescher/backups/hlm-v2-chart-recovery-personally-verified-20261218T063716Z
( cd "$BK/source" && sha256sum -c "$BK/manifests/source_post.sha256" )
```

## 3. Dry-run restoration plan

```bash
python3 hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py
```

Lists **1038** relative paths that would be restored from `source/`.

## 4. Isolated reconstruct (non-production)

```bash
TARGET=/tmp/hlm-v2-restore-verify-$$
python3 hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py \
  --apply-target --target-root "$TARGET" \
  --pre-restore-snapshot "/tmp/hlm-v2-pre-$"
```

**Do not** start `dashboard.service` or connect to Bybit in verify mode.

## 5. Production restore (operator-only, separate approval)

**Not authorized in this assignment.**

Required gates before any production apply:

1. Exchange flat; orders reconciled.
2. Pre-restore SHA256 manifest of production tree.
3. Byte restore from approved backup `source/`.
4. Post-restore `sha256sum -c` on target paths.
5. Restore **DISARMED** systemd drop-ins first (`zz-hlm-v2-modular-runtime.conf` DISARM values; disable `zzzz-hlm-v2-real-activation.conf`).
6. `systemctl --user daemon-reload` + restart **only** with operator authorization.
7. REAL reactivation **separate** explicit approval.

**Never restore:** `user_data` session JSON, `drawings.json`, order maps, trade_generation, or position authority from archives into production without independent reconciliation.

## 6. Configuration restore

Compare and apply from local freeze only:

```bash
FREEZE=/home/telgenbuescher/backups/hlm-v2-real-partially-verified-freeze-20261218T092510Z
diff -ru "$FREEZE/config/systemd/dashboard.service.d" ~/.config/systemd/user/dashboard.service.d
```

Default recovery posture: **DISARMED** unless operator documents intentional REAL flags.

## 7. Rollback

Pre-restore manifest + prior freeze backup + existing tag `HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218`.