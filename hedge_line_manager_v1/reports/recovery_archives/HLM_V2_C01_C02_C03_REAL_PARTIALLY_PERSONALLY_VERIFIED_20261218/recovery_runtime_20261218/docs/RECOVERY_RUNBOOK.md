# Recovery runbook — C01+C02+C03 production payload (2026-12-18)

**Not authorized in this assignment.** Operator must approve restoration separately.

## Identifiers

| Item | Value |
|------|--------|
| Proposed tag | `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` |
| Production manifest | `deploy_runtime.sha256` (1038 paths) |
| Local backup | `/home/telgenbuescher/backups/hlm-v2-c01-c02-c03-real-partially-verified-20261218T121725Z` |
| Utility | `hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py` |
| Production root | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |

## Preconditions

1. Explicit operator approval for production restoration.
2. Fresh authenticated **read-only** exchange verification — flat, no unknown exposure.
3. Backup current production source (full 1038 manifest) before any overwrite.
4. Resolve live orders/positions; do not restore mutable session state from archives.

## 1. Verify source authority (read-only)

```bash
PROD=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev
BK=/home/telgenbuescher/backups/hlm-v2-c01-c02-c03-real-partially-verified-20261218T121725Z
python3 hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py \
  --source-backup "$BK" --json
```

Expect `production_verify.ok == 1038`, `mismatches == 0`.

## 2. Isolated dry-run reconstruct (safe)

```bash
TARGET=/tmp/hlm-restore-verify-$$
python3 hedge_line_manager_v1/tools/hlm_v2_frozen_baseline_recovery_v1.py \
  --source-backup "$BK" --apply-target --target-root "$TARGET"
```

## 3. Stop production dashboard

```bash
systemctl --user stop dashboard.service
# verify termination: no listener on :3000; MainPID gone
pgrep -af 'python app.py'  # expect no :3000 owner
```

## 4. Pre-restore snapshot

Hash all 1038 manifest paths on production to a dated file before copying bytes.

## 5. Restore approved source only

Use utility with operator approval JSON if applying to production (tool enforces `--production-approval-file`). **This assignment does not execute `--apply-production`.**

Manual equivalent (only with approval): copy from `$BK/source/` preserving paths and modes; then:

```bash
( cd "$PROD" && sha256sum -c "$BK/manifests/source_post.sha256" )
```

## 6. Configuration

Restore systemd drop-ins from **local protected backup** — not from Git. Default to **DISARMED** REAL flags unless operator explicitly documents re-arming. Compare against `CONFIG_PRESERVATION_SANITIZED.md` flag **names** only.

```bash
systemctl --user daemon-reload
```

## 7. Controlled start

```bash
systemctl --user start dashboard.service
# verify: is-active, :3000 listener, /api/health 200
```

## 8. Never restore

- `user_data` session JSON, drawings, order maps, `trade_generation`, or position authority from old archives without reconciliation.

## 9. Personal functional verification

Separate operator session — do not treat Git preservation alone as runtime verification.

## Rollback

Pre-restore SHA256 manifest + local backup above + prior tags (`HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218`, partial freeze docs).