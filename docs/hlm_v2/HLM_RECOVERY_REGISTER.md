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


## TG103 - Shared LONG/SHORT dynamic BE development recovery

Date: 2026-12-27

Status: DEV_RECOVERY_VERIFIED / ACCEPTANCE_PENDING

Recovery commit:
1823193a9e5952a1c4a890d8ea09f22e18ba958d

Recovery tag:
HLM_V2_TG103_DEV_RECOVERY_20261227

Parent recovery:
527f65172edf6a6b2e83bb8dd7ec968ce8ad44cb

Correction:
- Shared direction-aware dynamic BE exit price authority.
- Removed stale LONG TP price fallback.
- Manual overrides remain independent.
- Confirmed fills reset automatic exits to current BE.
- No new modules, guards or synchronization mechanisms.

Verification:
- Targeted baseline: 9 passed, 5 failed.
- Targeted candidate: 14 passed, 0 failed.
- Existing baseline: 120 passed, 10 failed.
- Existing candidate: 120 passed, 10 failed.
- New regressions: 0.
- GitHub commit, recovery tag, push and remote verification: PASS.

Local recovery package:
~/backups/hlm-tg103-shared-be-KjNU9p4z/github-recovery-GVuS2C

Restore development checkpoint:

git clone --branch HLM_V2_TG103_DEV_RECOVERY_20261227 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-tg103-dev-restored

Expected restored HEAD:
1823193a9e5952a1c4a890d8ea09f22e18ba958d

Outstanding:
- Ten existing regression failures.
- Historical TG28B test collection error.
- Independent acceptance.
- Actual exchange execution verification.

Production deployment: NOT PERFORMED.
Production source remains unchanged.
TG60, TG81 and TG100 recovery checkpoints remain preserved.
TG103 does not supersede the deployed TG100 recovery.
Production deployment and REAL validation require separate approval.

---

## TG104 DEV Recovery — 2026-12-28

Status: DEV_RECOVERY_VERIFIED / ACCEPTANCE_PENDING

Recovery commit:
82f14607f85fd3bda348038affbba336a9c07d41

Recovery tag:
HLM_V2_TG104_DEV_RECOVERY_20261228

Parent recovery:
527f65172edf6a6b2e83bb8dd7ec968ce8ad44cb

Local recovery package:
/home/telgenbuescher/backups/hlm-tg104-flexible-entry-l0FIyT19/github-recovery-rSLLCJYe

Scope:
- Flexible LONG/SHORT entry validation.
- Market/Limit entry without mandatory prepared hedge lines.
- Subsequent LIVE hedge assignment.
- Two functional modules changed.
- Existing execution architecture preserved.
- TG103 excluded and separately preserved.

Verification:
- Targeted tests: 18/18 passed.
- Mock dispatch: 2/2 passed.
- Lifecycle baseline and candidate: 31 passed, 10 failed.
- New regressions: 0 in completed comparisons.
- Remote recovery tag verification: PASS.

Outstanding:
- Existing regression failures and safety classification.
- Full coordinator-authorized LIVE assignment execution.
- Actual entry and exchange confirmation.
- Independent acceptance.

Restore development checkpoint:

git clone --branch HLM_V2_TG104_DEV_RECOVERY_20261228 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-tg104-dev-restored

Expected restored HEAD:
82f14607f85fd3bda348038affbba336a9c07d41

Production deployment: NOT PERFORMED.
REAL validation: NOT AUTHORIZED.

## TG106 DEV Recovery

Recorded UTC: 2026-12-28T11:17:40Z

Status: DEV_RECOVERY_VERIFIED / ACCEPTANCE_PENDING

Recovery commit: 763a912ae1258d5584bed97eec04f213d7f5e539
Recovery tag: HLM_V2_TG106_DEV_RECOVERY_20261228
Parent: 82f14607f85fd3bda348038affbba336a9c07d41
Local recovery: /home/telgenbuescher/backups/hlm-tg106-persistence-FNUJT6Eq/implementation-EgQYLrrv/github-recovery-zgpu43g1

- LONG/SHORT integration: 2 passed.
- Targeted persistence safety: 4 passed.
- Test formatting corrected without semantic changes.
- Remote recovery tag verified.
- TG104 included; TG103 excluded.
- TG106 not deployed.
- Exchange write protection remains active.
- Independent final safety acceptance pending.


---

## Recovery register reconciliation

Recorded UTC: 2026-12-28T17:15:12Z

Scope: six previously unregistered remote recovery tags.
Existing register entries preserved unchanged.
Remote tag identity verified during reconciliation.
No new functional acceptance is inferred.

---

## TG107 / TG108 DEV Recovery

Recovery commit: f0c975aaba2e099c7ee96fe7838b4046496cab19

Recovery tag: HLM_V2_TG107_TG108_DEV_RECOVERY_20261228

Remote tag verification: PASS

Local recovery packages:

- /home/telgenbuescher/backups/hlm-tg107-be-rounding-ao8Q3dGI
- /home/telgenbuescher/backups/hlm-tg108-decimal-precision-RiFr2u2t
- /home/telgenbuescher/backups/hlm-tg108-decimal-precision-RiFr2u2t/github-recovery-of7EzPSl

Status and scope:

- BE rounding and decimal precision development checkpoint.
- Remote recovery identity verified.
- Full functional acceptance not established by this register audit.

Restore into a new isolated directory only:

```bash
git clone --branch HLM_V2_TG107_TG108_DEV_RECOVERY_20261228 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-restored-f0c975aa
```

Expected restored HEAD: f0c975aaba2e099c7ee96fe7838b4046496cab19

Verify HEAD, source checksums and isolated QA before use.
Production restoration requires separate operator approval.

---

## TG107 / TG108 / TG109 DEV Recovery

Recovery commit: d06252c23e2ce3dac6940ea1d38009d919af51d1

Recovery tag: HLM_V2_TG107_TG108_TG109_DEV_RECOVERY_20261228

Remote tag verification: PASS

Local recovery packages:

- /home/telgenbuescher/backups/hlm-tg109-price-format-WvUm5ynl
- /home/telgenbuescher/backups/hlm-tg109-price-format-WvUm5ynl/tg109-a-bI7FQwH3/github-recovery-cTneqMMq

Status and scope:

- Cumulative rounding, precision and price-format recovery.
- Remote recovery identity verified.
- Full functional acceptance not established by this register audit.

Restore into a new isolated directory only:

```bash
git clone --branch HLM_V2_TG107_TG108_TG109_DEV_RECOVERY_20261228 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-restored-d06252c2
```

Expected restored HEAD: d06252c23e2ce3dac6940ea1d38009d919af51d1

Verify HEAD, source checksums and isolated QA before use.
Production restoration requires separate operator approval.

---

## Chart Full Orderbook Toggle

Recovery commit: 251f0baa523ae764a02956a46265c5d2b241693e

Recovery tag: HLM_CHART_FULL_ORDERBOOK_TOGGLE_V1_QA_RECOVERY_20261228

Remote tag verification: PASS

Local recovery packages:

- /home/telgenbuescher/backups/hlm-full-ob-toggle-Y0m4bXV6
- /home/telgenbuescher/backups/hlm-ob-final-qa-mcZDAHKc
- /home/telgenbuescher/backups/hlm-ob-github-recovery-II40udU1
- /home/telgenbuescher/backups/hlm-ob-production-deploy-ZNxWsQr2

Status and scope:

- Full orderbook collapse and expand functionality.
- Remote recovery identity verified.
- Deployment recovery package preserved.
- Complete operator acceptance not established.

Restore into a new isolated directory only:

```bash
git clone --branch HLM_CHART_FULL_ORDERBOOK_TOGGLE_V1_QA_RECOVERY_20261228 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-restored-251f0baa
```

Expected restored HEAD: 251f0baa523ae764a02956a46265c5d2b241693e

Verify HEAD, source checksums and isolated QA before use.
Production restoration requires separate operator approval.

---

## Chart Drawing Management P11 QA

Recovery commit: 54e0335fc11e4a9e90992b83df025922e976ff96

Recovery tag: HLM_CHART_DRAWING_P11_QA_PENDING_20261228

Remote tag verification: PASS

Local recovery packages:

- /home/telgenbuescher/backups/hlm-drawing-routing-p8-060pqViv
- /home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3
- /home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3/github-recovery-kOu9pbj9

Status and scope:

- Chart drawing and trendline development recovery.
- QA_PENDING checkpoint.
- Not a complete HLM functional acceptance baseline.

Restore into a new isolated directory only:

```bash
git clone --branch HLM_CHART_DRAWING_P11_QA_PENDING_20261228 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-restored-54e0335f
```

Expected restored HEAD: 54e0335fc11e4a9e90992b83df025922e976ff96

Verify HEAD, source checksums and isolated QA before use.
Production restoration requires separate operator approval.

---

## Chart Drawing P15 Operator Acceptance

Recovery commit: 5e4ed333763ac14ea07ab1b2755aa96eb8c8143c

Recovery tag: HLM_CHART_DRAWING_P11_OPERATOR_ACCEPTED_20261228

Remote tag verification: PASS

Local recovery packages:

- /home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3
- /home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3/pre-deployment-tpxdGtHl
- /home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3/p15-finalization-7Ihw3EnG

Status and scope:

- Trendline timeframe visibility accepted by operator.
- Overall HLM QA remains pending.
- Does not establish full drawing lifecycle acceptance.
- Earlier QA_PENDING checkpoint remains preserved.

Restore into a new isolated directory only:

```bash
git clone --branch HLM_CHART_DRAWING_P11_OPERATOR_ACCEPTED_20261228 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-restored-5e4ed333
```

Expected restored HEAD: 5e4ed333763ac14ea07ab1b2755aa96eb8c8143c

Verify HEAD, source checksums and isolated QA before use.
Production restoration requires separate operator approval.

---

## SIM / REAL Separation Predevelopment Recovery

Recovery commit: 4734a8a3b1af1c1bfed18751dbecd703be16a604

Recovery tag: HLM_SIM_REAL_SEPARATION_PREDEV_RECOVERY_20261228

Remote tag verification: PASS

Local recovery packages:

- /home/telgenbuescher/backups/hlm-sim-separation-xUB4meMq
- /home/telgenbuescher/backups/hlm-sim-separation-xUB4meMq/source-supplement-gNtiLQkF
- /home/telgenbuescher/backups/hlm-sim-separation-xUB4meMq/publication-review-dSkE9E
- /home/telgenbuescher/backups/hlm-sim-separation-xUB4meMq/github-recovery-i7nwe8

Status and scope:

- Status: PREDEV_RECOVERY_REMOTE_VERIFIED.
- Production base: 46825f1f9b30b2e0727204eea9c79bc0ff81683f.
- Branch: dev/hlm-sim-real-separation-20261228.
- Annotated tag object: b859f43bf24237d14b98a800d0f2a5cc4aa92f81.
- 153 selected changed/new files verified byte-for-byte.
- 109 tracked changes and 44 new HLM files.
- Local state recovery preserved separately.
- Local state snapshot is not an atomic runtime backup.
- Functional acceptance pending.
- SIM baseline: 40 passed, 2 failed.
- SIM/REAL separation implementation not started.
- Production source and Git state unchanged.
- No restart, exchange access or REAL activation.

Restore into a new isolated directory only:

```bash
git clone --branch HLM_SIM_REAL_SEPARATION_PREDEV_RECOVERY_20261228 --single-branch git@github.com:telge1/100_50_hedge_bot.git hlm-restored-4734a8a3
```

Expected restored HEAD: 4734a8a3b1af1c1bfed18751dbecd703be16a604

Verify HEAD, source checksums and isolated QA before use.
Production restoration requires separate operator approval.

---

## HLM Master Operating Protocol V5.7 Recovery

Recorded UTC: 2026-12-28T17:31:52Z

Status: PROTOCOL_REMOTE_CONTENT_VERIFIED

Global Master Development Protocol: V1.0.5
HLM Master Operating Protocol: V5.7

Recovery commit:
918312782c9b4a6108308553816f2dae2751f847

Recovery branch:
docs/hlm-recovery-register-20261227

Recovery tag:
Not created; documentation checkpoint identified by full commit.

Repository:
telge1/100_50_hedge_bot

Protocol path:
src/hlm/Master_Prompt.md

Active protocol SHA256:
ae1779ed829245453ce3e49fcec30281be2196a33a440cdffcf9b881c14d84d5

Previous V5.6 SHA256:
32f10ce35c6d38cedb59b3c281e1273fefff9f499000eea9b5bafe76435c7d37

Local recovery and verification evidence:
/home/telgenbuescher/backups/hlm-protocol-v57-oY3VQmzt

Scope:
- Mandatory central recovery registration, Section 26.9.
- Historical V5.5 and V5.6 rules preserved.
- Local V5.7 activation verified.
- GitHub commit and remote protocol content verified.
- Existing recovery register preserved.
- 1768 existing remote tag references preserved.
- No functional source or production changes.
- No restart, exchange access or REAL activation.

Restoration:
- Retrieve src/hlm/Master_Prompt.md from the exact recovery commit.
- Verify the V5.7 SHA256 recorded above.
- Alternatively use the verified local V5.7 recovery copy.
- Preserve the currently active protocol before replacement.
- Protocol restoration requires operator authorization.

Limitations:
- Documentation recovery only.
- No functional or runtime acceptance inferred.
- No independent functional QA required for this documentation change.
- SIM predevelopment ancestry and restoration audit remains pending.


## SIM Predevelopment Recovery — Verification Supplement

Recorded UTC: 2026-12-28T17:50:33Z

Status: INDEPENDENT_SOURCE_RESTORE_VERIFIED

Recovery commit:
4734a8a3b1af1c1bfed18751dbecd703be16a604

Recovery tag:
HLM_SIM_REAL_SEPARATION_PREDEV_RECOVERY_20261228

Verification results:
- Remote recovery tag and commit verified.
- Independent non-shallow GitHub recovery fetch completed.
- Git object integrity PASS.
- Recovery parent already contained in chart history.
- Exactly one additional commit relative to two historical references.
- Published source files: 153/153 byte-exact.
- Supplementary source files: 7/7 checksum PASS.
- Local source and state recovery checksums PASS.
- Final audit evidence checksums PASS.

Limitations:
- No complete runtime restoration performed.
- No functional or operational acceptance inferred.
- Retrospective ancestry verification does not erase
  the original pre-push verification deviation.
- P10 implementation approved but not yet performed.
- REAL activation remains unauthorized.

Audit evidence:
/home/telgenbuescher/backups/hlm-sim-separation-xUB4meMq/recovery-audit-rwjWMLVL

## HLM_DUAL_MANUAL_PARTIAL_TP — P25

Recorded UTC: 2026-12-31T18:25:05Z

Status: DEPLOYED_TECHNICAL_QA_PASS_REAL_QA_PENDING

Mode: CONTROLLED / MANUAL_CLI.

Protocol authority:
GLOBAL V1.0.7 / HLM V5.9.

Technical QA: 152/152 checks passed.
Production deployment: PASS.
Served JavaScript verification: PASS.
Dashboard health: HTTP 200.
Dashboard browser acceptance: OPERATOR_ACCEPTED.

Production source:
/home/telgenbuescher/projects/spread_recovery_hedge_short_dev

Production branch: hlm-v2.
Production HEAD:
46825f1f9b30b2e0727204eea9c79bc0ff81683f

Recovery repository:
telge1/100_50_hedge_bot

Recovery branch:
dev/hlm-dual-manual-partial-tp-20261231

Baseline commit:
630727b70386c119c37e6c76bb8c94c4ecd2b719

Correction commit:
2538ea3603014506d741743d3797d9c0f4709de0

Recovery tag:
HLM_DUAL_MANUAL_PARTIAL_TP_DEPLOYED_20261231

Remote branch and peeled tag verified against
the exact correction commit.

Approved correction:
Two JavaScript files, 49 insertions, 4 deletions.

Pre-existing production JavaScript changes were
preserved in a separate baseline commit.

The recovery branch is not a complete snapshot
of the current production worktree.

Local recovery package:
/home/telgenbuescher/backups/hlm-partial-tp-p22a-8LVjzgj5/p23-final-recovery-LKZkSKUy

Recovery archive:
/home/telgenbuescher/backups/hlm-partial-tp-p22a-8LVjzgj5/p23-final-recovery-LKZkSKUy.tar.gz

Archive SHA256:
f2585ee8a28a9ecf2280aab438718649ea0a9101adc3a957a4082817ce3030b7

Pre-deployment recovery:
/home/telgenbuescher/backups/hlm-partial-tp-p22a-8LVjzgj5/p24-production-recovery-mYI2eFX8

Runtime recovery:
/home/telgenbuescher/backups/hlm-partial-tp-p22a-8LVjzgj5/p24-production-recovery-mYI2eFX8/runtime-final-nXgzyutJ

Git recovery bundle:
/home/telgenbuescher/backups/hlm-partial-tp-p22a-8LVjzgj5/p25-publication-OdGtvWDd/recovery.bundle

Publication evidence:
/home/telgenbuescher/backups/hlm-partial-tp-p22a-8LVjzgj5/p25-publication-OdGtvWDd/publication-evidence.txt

Recovery instructions:
Obtain separate operator approval for restoration.
Verify authenticated exchange safety and resolve
active or unresolved trading lifecycles.
Stop dashboard.service and verify the affected
dashboard process and listener have stopped.
Verify source-before.sha256 in the recovery directory.
Restore only the two approved JavaScript files
from the before directory into:
/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/static/js/research/
Verify restored bytes and JavaScript syntax.
Restart dashboard.service under approved write
protection and verify health, runtime and browser.

Runtime-state restoration requires separate approval
and reconciliation against current exchange state.
Do not restore historical runtime state automatically.

Operational deviation:
The initial dashboard stop reached its systemd
shutdown timeout. The dashboard subsequently
restarted successfully. The Orderbook collector
was not modified.

Historical pre-development recovery-tag deviation
remains documented and unresolved.

REAL writes remain disabled at this checkpoint.
REAL reactivation after Git/recovery finalization
has been explicitly approved by the operator.

Practical LONG and SHORT acceptance remains pending.
Overlapping workspace responses have not been
fully verified in practical browser operation.

No REAL test orders have been submitted.
