# HLM V2 – Central Recovery Register

Date: 2026-12-27

Status: SOURCE RECOVERY VERIFIED
Independent GitHub source recovery: PASS

## 1. Accepted LONG baseline – TG60

Commit:
592da5c4a77f4947bd52dcfd30adb60234e1a35e

Recovery branch:
recovery/hlm-v2-long-tg60-20261227

Recovery tag:
HLM_V2_LONG_TG60_RECOVERY_20261227

Original operator acceptance tag:
HLM_V2_LONG_TG60_OPERATOR_ACCEPTED_20261223

The accepted LONG baseline is preserved unchanged.

## 2. SHORT production baseline – TG81

Commit:
04b799ad7fac87ba417a6cafc5686abd8ac8f6a1

Recovery branch:
recovery/hlm-v2-short-tg81-20261227

Recovery tag:
HLM_V2_SHORT_TG81_RECOVERY_20261227

Source snapshot commit:
fb18a411c737af12d5110ca13f73bbd649d17339

Includes:
- Verified cumulative SHORT production corrections.
- 153 preserved changed/new source and documentation files.
- TG81 regression test and patch.
- 16 exact verified regression test source versions.
- Source SHA256 manifests.
- HLM change journal.

TG81 focused regression QA: PASS.
Broader regression QA: 135 passed, 7 historical failures.
Identical baseline and candidate failure sets.
New TG81 regressions: 0.

TG90 operator test:
- Shared Break-Even tick confirmed by operator.
- Partial TP and automatic Close Rest confirmed by operator.
- Close Rest trigger amendment confirmed by exchange.
- Re-Hedge trigger amendments confirmed by exchange.
- Amended trigger prices retained until cancellation.

Known open items:
- Frontend observability may falsely classify successful amendments
  as rejected.
- Possible delayed UI refresh.
- Full subsequent Re-Hedge cycle requires further verification.
- Seven historical automated test failures remain documented.

No TG82 functional changes included.

## 3. Later LONG development snapshot – NOT acceptance baseline

Commit:
2df09bc2d967009b9b4865a371bc7f830d904098

Recovery branch:
recovery/hlm-v2-long-wip-20261227

Original local base:
2cbaf40919ce3213f2e11ccf8ac5a0a7e89a5186

Includes two separately preserved local changes:
- src/hlm/Master_Prompt.md
- src/hlm/reconciliation/flat_position_lifecycle.py

This snapshot is preserved for recovery only.
It is not independently functionally verified.
Do not substitute it for the accepted LONG TG60 baseline.

## 4. External dependency versions

Trading Research Platform:
7696363eb95960bd51e10c319228e35a4ffd4e66

Orders HLM:
f911d2ceb51626ac64336343fb4509b20cb98b9e

Both dependency commits matched their remote branch heads
during the recovery verification on 2026-12-27.

## 5. Local recovery locations

Primary recovery package:
~/backups/hlm-long-short-final-eQjsYJYh

Independent GitHub restoration:
~/backups/hlm-long-short-final-eQjsYJYh/remote-restore-oihUjycH

TG76 deployment:
~/backups/hlm-tg76-deploy-mKSQG1CD

TG77 verified:
~/backups/hlm-tg77-verified-bopsUix6

TG77 deployment:
~/backups/hlm-tg77-deploy-zhcTXjTa

TG78 deployment:
~/backups/hlm-tg78-deploy-NV8TQJX3

TG79 deployment:
~/backups/hlm-tg79-deploy-3s0T57vN

TG80 candidate:
~/backups/hlm-tg80-candidate-dFWDyfTq

TG80 deployment:
~/backups/hlm-tg80-deploy-E3PxuPuc

TG81 candidate:
~/backups/hlm-tg81-candidate-FwV51N0M

TG81 deployment:
~/backups/hlm-tg81-deploy-5VlXTi6w

## 6. Independent recovery verification

GitHub fetch into fresh independent bare repository: PASS.
No dependency on local Git object alternates.
Git object integrity check (git fsck): PASS.
Remote branch and tag commit identity: PASS.
153 SHORT snapshot files restored and SHA256 verified.
2 LONG WIP snapshot files restored and SHA256 verified.
16 verified QA test sources restored and SHA256 verified.
1215 accepted LONG paths listed within checked source directories.

No production code changes.
No service restart.
No live exchange access.

## 7. Recovery instructions

Restore into a NEW isolated directory only.

SHORT:

git clone --branch HLM_V2_SHORT_TG81_RECOVERY_20261227 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-short-tg81-restored

LONG:

git clone --branch HLM_V2_LONG_TG60_RECOVERY_20261227 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-long-tg60-restored

Verify the resulting commit using:

git rev-parse HEAD
git fsck --full

Compare HEAD against the exact commit documented above.
Restore the pinned external dependency versions.
Verify source checksums and run isolated regression QA.

Private service configurations and exchange credentials are
not part of the GitHub recovery snapshot.

A complete new-server redeployment additionally requires
private configuration recovery, dependency installation,
controlled runtime verification and separate operator approval.

Never restore obsolete active trade state blindly.

## 8. Immutable recovery policy

Never rewrite or force-update these recovery tags.
Never rewrite their recovery branches.
Do not develop directly on the recovery branches.

Create new development branches from the appropriate baseline.

Do not use git reset, git clean or checkout operations
against the running production directory for recovery.

Documentation changes belong in separate documentation commits.

Production activation requires separate operator approval.

Central documentation branch:
docs/hlm-recovery-register-20261227



---

## 9. SHORT TG100 - Latest deployed recovery checkpoint

Date: 2026-12-27

Status: DEPLOYED / GITHUB_RECOVERY_VERIFIED

Recovery commit:
527f65172edf6a6b2e83bb8dd7ec968ce8ad44cb

Recovery tag:
HLM_V2_SHORT_TG100_RECOVERY_20261227

Parent recovery: SHORT TG81
04b799ad7fac87ba417a6cafc5686abd8ac8f6a1

Includes:
- TG97 emergency-lock persistence correction.
- TG100 direction-aware Close Rest quantity correction.
- Current production chart.js and style.css.
- Verified QA test sources and SHA256 manifests.

Verification:
- 13,127 production files matched.
- Five changed runtime files captured byte-for-byte.
- GitHub push and remote commit verification: PASS.
- LONG TG60 and SHORT TG81 preserved.
- TG100 focused regression: 8 passed.
- Extended baseline and candidate: 28 passed, 2 failed.

Local recovery packages:
~/backups/hlm-tg97-emergency-lock-T2ctXtDF
~/backups/hlm-tg100-close-rest-7wYjdAol
~/backups/hlm-tg100-close-rest-7wYjdAol/github-recovery-v7gJaa84

Latest SHORT source restoration:

git clone --branch HLM_V2_SHORT_TG100_RECOVERY_20261227 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-short-tg100-restored

Expected restored HEAD:
527f65172edf6a6b2e83bb8dd7ec968ce8ad44cb

Use TG100 for the latest captured SHORT source state.
TG81 remains available as the earlier recovery checkpoint.
Accepted LONG TG60 remains unchanged.

Outstanding:
- Corrected TG100 REAL functional acceptance.
- Existing regression failures.
- Complete independent regression acceptance.
- Separate dashboard shutdown timeout issue.

Source recovery only. Credentials, databases and live
trading session state are not included.

SHORT development paused by operator decision.
Production restoration requires separate approval.
