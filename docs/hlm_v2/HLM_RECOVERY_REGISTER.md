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

## 2026-12-30T09:56:34Z — HLM_WS_REST_DIAGNOSTICS_V2 — PRE_IMPLEMENTATION
- Production baseline: `46825f1f9b30b2e0727204eea9c79bc0ff81683f`
- Remote predecessor: `deadae76f916c1b4e58b71eed90f03e1740071c1`
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- Sleep candidate: `/home/telgenbuescher/backups/hlm-ws-rest-delay-TXJDURuC`
- Original source fingerprints: verified.
- Production deployment: not authorized.

## 2026-12-30T09:56:35Z — HLM_WS_REST_DIAGNOSTICS_V2 — VERIFICATION
- Baseline: `46825f1f9b30b2e0727204eea9c79bc0ff81683f`
- Remote predecessor: `deadae76f916c1b4e58b71eed90f03e1740071c1`
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- Patch: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/HLM_WS_REST_DIAGNOSTICS_V2.patch`
- Sleep candidate: `/home/telgenbuescher/backups/hlm-ws-rest-delay-TXJDURuC`
- Technical status: BLOCKED_UNVERIFIED
- Pytest exit code: 4
- Diagnostic audit exit code: 1
- Diagnostic audit: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/logs/diagnostic-event-coverage.json`
- Node.js: v22.12.0, read-only isolated binary.
- QA mount: /tmp/work.
- QA tools: /tmp/qa-tools.
- Production source fingerprints: unchanged.
- Production log persistence: not verified.
- Production deployment: not authorized.
- Git publication: pending verified destination.
- Recovery: verified before/after manifests; no deployed changes to restore.

## 2026-12-30T09:59:30Z — HLM_WS_REST_DIAGNOSTICS_V2 — QA_RESUME
- Baseline: `46825f1f9b30b2e0727204eea9c79bc0ff81683f`
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- TRP dependency copy: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/trp-dependency-8vLSp6QL`
- Candidate: unchanged and hash-verified.
- Technical status: BLOCKED_UNVERIFIED
- Pytest exit code: 2
- Diagnostic audit exit code: 2
- QA log: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/logs/technical-verification-trp-resume.log`
- Production source: unchanged.
- Production deployment: not authorized.
- REAL test: not authorized.

## 2026-12-30T10:01:06Z — HLM_WS_REST_DIAGNOSTICS_V2 — QA_DEPENDENCY_FIX
- Baseline: `46825f1f9b30b2e0727204eea9c79bc0ff81683f`
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- QA run: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/qa-dependency-fix-KCqqBHXU`
- Existing candidate: unchanged.
- Missing QA dependencies: timebase, fixed_cycle_hedge_bot, order_engine.
- Dependency sources: exact production bytes.
- Untracked timebase.py: recovery preserved, Git publication pending.
- Technical status: BLOCKED_UNVERIFIED
- Pytest exit code: 2
- Diagnostic audit exit code: 2
- QA log: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/qa-dependency-fix-KCqqBHXU/technical-verification.log`
- Production deployment: not authorized.
- REAL test: not authorized.

## 2026-12-30T10:11:45Z — HLM_WS_REST_DIAGNOSTICS_V2 / QA_COMPLETE_SOURCE_FIX
- Baseline: `46825f1f9b30b2e0727204eea9c79bc0ff81683f`
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- QA run: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/qa-complete-source-fix-30hZZ3po`
- Status: BLOCKED_UNVERIFIED
- Reason: REGRESSION_TEST_FAILURE
- Module import status: 0
- Collection status: 0
- Regression status: 1
- Diagnostic audit status: 2
- Source integrity: PASS
- Existing diagnostic implementation reused without reimplementation.
- Sleep policy: initial=1.0s, retry=1.0s, attempts=2.
- Dependency completion: isolated QA only.
- Production deployment: not authorized or performed.
- Git publication: pending separate verified finalization.

## 2026-12-30T10:16:19Z — HLM_WS_REST_DIAGNOSTICS_V2 / QA_BASELINE_COMPARISON
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- QA comparison: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/qa-baseline-comparison-nmVMaUKT`
- Status: BASELINE_FAILURES_REPRODUCED_COVERAGE_PENDING
- Reason: NO_NEW_REGRESSIONS_IN_COMPARATIVE_TEST_SCOPE
- Baseline pytest exit code: 1
- Candidate pytest exit code: 1
- Source integrity: PASS
- Original implementation and test expectations unchanged.
- Production deployment not performed.

## 2026-12-30T10:27:41Z — HLM_WS_REST_DIAGNOSTICS_V2 / FINALIZE
- Baseline: `46825f1f9b30b2e0727204eea9c79bc0ff81683f`
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- Finalization: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/finalize-kG7FdMJ6`
- Status: TARGETED_QA_PASS_GIT_AUTHORITY_PENDING
- Reason: EXISTING_RUNTIME_SOURCE_NOT_RECONCILED_WITH_GIT
- Targeted tests: 0
- Diagnostic audit: 0
- Git authority: 2
- Git status: BLOCKED_SOURCE_AUTHORITY
- Commit: NOT_CREATED
- Branch: NOT_CREATED
- Recovery tag: NOT_CREATED
- Deployment status: PACKAGE_PREPARED_SAFETY_PREFLIGHT_PENDING
- Source integrity: PASS
- Baseline comparison: 91 passed / 3 existing failures in both variants.
- No new regressions observed in the compared test scope.
- Close-Rest baseline failures remain unresolved.
- No service restart or REAL activation performed.

## 2026-12-30T10:35:54Z — HLM_WS_REST_DIAGNOSTICS_V2 / GIT_AUTHORITY_RECONCILIATION
- Parent baseline: `46825f1f9b30b2e0727204eea9c79bc0ff81683f`
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- Git reconciliation: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/git-authority-reconciliation-plNFrmLV`
- Status: GIT_RECONCILED_REMOTE_VERIFIED_DEPLOYMENT_PENDING
- Reason: PRODUCTION_SAFETY_PREFLIGHT_REQUIRED
- Reconciled baseline commit: 1e90962c494f8877123c005931733c05b4833b90
- Diagnostics commit: 4025de694c663327884a2ac6b90f1f55408b62af
- Baseline recovery tag: HLM_RUNTIME_BASELINE_RECOVERY_20261230T103507Z
- Diagnostics recovery tag: HLM_WS_REST_DIAGNOSTICS_V2_QA_PENDING_20261230T103507Z
- Development branch: dev/hlm-ws-rest-diagnostics-v2-reconciled-20261230T103507Z
- Git publication status: REMOTE_BRANCH_AND_BOTH_TAGS_VERIFIED
- Sleep tests: 6/6 verified.
- Targeted event tests: 8/8 verified.
- Combined diagnostic coverage: 18/18.
- Existing baseline failures: 3.
- Two Close-Rest failures remain unresolved.
- No new regressions observed in compared scope.
- Source integrity: PASS
- No production deployment or REAL activation performed.

## 2026-12-30T10:42:58Z — HLM_WS_REST_DIAGNOSTICS_V2 / CONTROLLED_DEPLOYMENT
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7`
- Preflight: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/controlled-deployment-DcNyLp2t`
- Baseline commit: `1e90962c494f8877123c005931733c05b4833b90`
- Diagnostics commit: `4025de694c663327884a2ac6b90f1f55408b62af`
- Status: BLOCKED_PREDEPLOYMENT_SAFETY
- Reason: UNRESOLVED_CLOSE_REST_FAILURES_AND_LIVE_SAFETY_STATE_UNVERIFIED
- Source integrity: PASS
- Existing technical QA evidence preserved.
- Production files not installed during blocked preflight.
- No service restart or automatic REAL orders performed.

## HLM_WS_REST_DIAGNOSTICS_V2 — 2026-12-30T14:04:03Z

- Status: DEPLOYED_DISARMED
- Diagnostics: `4025de694c663327884a2ac6b90f1f55408b62af`
- Recovery: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/deployment-final-oZuGRm3R`
- Rollback: `/home/telgenbuescher/backups/hlm-ws-rest-diagnostics-v2-IpdhrKY7/deployment-final-oZuGRm3R/rollback`
- REAL activation pending.

## HLM_DUAL_MANUAL_PARTIAL_TP_P23

Recorded UTC: 2026-12-31T17:57:13Z

Status: TECHNICAL_QA_PASS_DEPLOYMENT_PENDING

Production baseline: 46825f1f9b30b2e0727204eea9c79bc0ff81683f

Recovery directory:
/home/telgenbuescher/backups/hlm-partial-tp-p22a-8LVjzgj5/p23-final-recovery-LKZkSKUy

Recovery archive:
/home/telgenbuescher/backups/hlm-partial-tp-p22a-8LVjzgj5/p23-final-recovery-LKZkSKUy.tar.gz

Archive SHA256:
f2585ee8a28a9ecf2280aab438718649ea0a9101adc3a957a4082817ce3030b7

Technical QA: 152 previously reported checks PASS.
Candidate integrity: PASS.
Patch applicability: PASS.
Production integrity: PASS.

Browser and practical LONG/SHORT acceptance pending.
Production deployment requires separate approval.
Git finalization and remote registration pending.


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

## P28.3A – Partial TP E2E diagnostic candidate

UTC: 2027-01-01T09:42:15Z

Status: QA_PENDING

Production HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f

Previous incomplete candidate: /home/telgenbuescher/backups/hlm-partial-tp-p28.3-MyyQY2fU

Current recovery: /home/telgenbuescher/backups/hlm-partial-tp-p28.3a-YLiLUVnK

Patch fingerprint: 8b10797bded728900748c2d05373022b2a794ac8f28fd7f3621afea099977e3d  /home/telgenbuescher/backups/hlm-partial-tp-p28.3a-YLiLUVnK/p28.3a-diagnostics.patch

Original logic preservation, syntax and patch applicability verified.

Trace persistence and operational verification pending.

Production unchanged. No restart or exchange access.

Remote recovery publication pending.

Restoration requires separate approval; original bytes in before/.


## P28.4D – Partial TP logging verification

UTC: 2027-01-01T09:55:00Z

Status: QA_PENDING

Production HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f

Recovery: /home/telgenbuescher/backups/hlm-partial-tp-p28.4c-JPNAmp2K

QA evidence: /home/telgenbuescher/backups/hlm-partial-tp-p28.4c-JPNAmp2K/logging-qa-p284d-RfgzrPlz/verification.log

Patch fingerprint: a39ddf76685f831d5f4b129cf11460e17e494e6fcebc646d7f51fdc9324d0492  /home/telgenbuescher/backups/hlm-partial-tp-p28.4c-JPNAmp2K/p28.4c-diagnostics.patch

Isolated logging persistence verified in chart.log and hlm_app.log.

Browser transport and operational acceptance pending.

Production unchanged. No exchange access.

Git publication and deployment pending.


## P28.5 – Diagnostic deployment preparation

UTC: 2027-01-01T09:57:11Z

Status: QA_PENDING / DEPLOYMENT_PREPARED

Production HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f

Recovery directory: /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et

Recovery archive: /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et/recovery.tar.gz

Archive fingerprint: 4f42e209f5151f91d4d1f5b8e41af5f5cc23f58c0116a2a6c8caf01ae65c797c  /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et/recovery.tar.gz

Eight files; 521 diagnostic insertions; zero deletions.

Exact patch application and archive restoration bytes verified.

Isolated component and main log persistence verified.

Browser delivery and operational validation pending.

Git publication and remote verification pending.

No deployment, restart or REAL operation performed.

Restoration prerequisites: /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et/RECOVERY_INSTRUCTIONS.txt


## P28.8 Git recovery publication policy — pre-implementation

UTC: 2027-01-01T10:21:20Z
Classification: QA_PENDING
Production HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f
Local recovery: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-gWnSVzBD
Source fingerprints: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-gWnSVzBD/source-before.sha256
Archive verification: PASS
New Git checkpoint: pending
Remote verification: pending
Deployment: not performed
Restoration: exact affected files only from before/ after separate operator approval.


## P28.8 Git recovery publication policy — pre-implementation

UTC: 2027-01-01T10:22:32Z
Classification: QA_PENDING
Production HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f
Local recovery: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-po4WLkaU
Source fingerprints: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-po4WLkaU/source-before.sha256
Archive verification: PASS
New Git checkpoint: pending
Remote verification: pending
Deployment: not performed
Restoration: exact affected files only from before/ after separate operator approval.


## P28.8B Recovery publication policy candidate
UTC: 2027-01-01T10:26:28Z
Classification: QA_PENDING
Candidate: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-po4WLkaU/after/hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py
Patch: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-po4WLkaU/p28.8-recovery-policy.patch
Fingerprints: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-po4WLkaU/candidate.sha256
QA: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-po4WLkaU/qa-p288b-BHAU2eCR/verification.log
Focused Git verification: 13/13 passed
Production source unchanged
Git publication and deployment pending


## P28 partial TP diagnostics and recovery publication policy

UTC: 2027-01-01T10:30:37Z
Classification: QA_PENDING
Production HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f
Policy commit: bfeaa308210362b6ee54869857ed42f178d1952c
Exact source baseline: ac8fe1ef38cb98c29ed4de410eb9fa11dea3d2dd
Diagnostic recovery commit: d50ccd5efbd0be1cd53d6a097d311582e4618949
Recovery branch: dev/hlm-partial-tp-diagnostics-20270101
Recovery tag: HLM_PARTIAL_TP_DIAGNOSTICS_QA_PENDING_20270101
Remote branch and peeled tag: verified
Policy recovery: /home/telgenbuescher/backups/hlm-git-recovery-policy-p28.8-po4WLkaU
Diagnostics recovery: /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et
Publication evidence: /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et/publication-p288c-YDqWM5lw
Incremental bundle prerequisite: 2538ea3603014506d741743d3797d9c0f4709de0
Policy QA: 13/13 PASS
Production diagnostic bytes: verified
Dashboard PID: 1806930 unchanged
REAL writes: disabled
Browser and actual LONG/SHORT acceptance: pending
Partial TP duplicate root cause: unconfirmed
Remote recovery-register synchronization: pending
Restoration: separate operator approval required.
Restore only approved source paths from respective before directories.
Runtime restoration requires current exchange reconciliation.


## P29.1 REAL reactivation — pre-activation recovery
UTC: 2027-01-01T10:38:36Z
Classification: QA_PENDING operational validation
Recovery commit: d50ccd5efbd0be1cd53d6a097d311582e4618949
Recovery tag: HLM_PARTIAL_TP_DIAGNOSTICS_QA_PENDING_20270101
Remote recovery verification: PASS
Activation and restart: operator authorized
Exchange flat: operator confirmed
Local activation recovery: /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et/real-reactivation-p291-0UXgBC3q
Runtime recovery verification: PASS
Restoration: separately approved restoration of temporary protection and reconciliation of current exchange state.


## P29.1 REAL reactivation
UTC: 2027-01-01T10:38:37Z
Activation approval: operator granted
Dashboard PID: 1831463
Dashboard health: HTTP 200
Temporary write protection: removed
REAL configuration: restored
Trace initial environment: FULL
Activation recovery: /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et/real-reactivation-p291-0UXgBC3q
Log baseline: /home/telgenbuescher/backups/hlm-partial-tp-p28.5-YEwOR6et/real-reactivation-p291-0UXgBC3q/log-baseline.txt
Test orders submitted by CLI: none
Practical acceptance: pending
Remote activation register synchronization: pending


## P29.7 Partial TP classification correction

- UTC: 2027-01-01T11:17:47Z
- Assignment: P29.5B / P29.6 / P29.7
- Root cause: bound drawing misclassified as canonical REAL overlay.
- Correction: one existing condition refined; one source file.
- Source: dashboard/research_charts/hlm_live_partial_tp_overlay_v1.py
- Deployed SHA256: e5be2c550fed4f9b7c9ec41a631e567cd0ac360e3a3371c047c102bd07e16658
- Recovery directory: /home/telgenbuescher/backups/hlm-partial-tp-p29.5b-FDh4dm5u
- Deployment recovery: /home/telgenbuescher/backups/hlm-partial-tp-p29.5b-FDh4dm5u/deployment-p296-vfEHIG2w
- Publication directory: /home/telgenbuescher/backups/hlm-partial-tp-p29.5b-FDh4dm5u/publication-p297-Nkq2bUgz
- Recovery branch: dev/hlm-partial-tp-diagnostics-20270101
- Parent commit: d50ccd5efbd0be1cd53d6a097d311582e4618949
- Correction commit: 02aab749677d0f1d90db66d3abd052fc06d7667c
- Recovery tag: HLM_PARTIAL_TP_CLASSIFICATION_QA_PENDING_20270101
- Remote verification: PASS
- Focused offline regression verification: 18/18 PASS.
- Original observed duplicate defect reproduced before correction.
- Production deployment and dashboard health: PASS.
- Trading logic and order-binding changes: NONE.
- Temporary REAL write protection: ACTIVE.
- Full browser and terminal lifecycle acceptance: PENDING.
- REAL test: NONE.
- Classification: QA_PENDING.

## P29.8 REAL reactivation

- UTC: 2027-01-01T11:20:41Z
- Operator approval: granted.
- Exchange FLAT: operator confirmed.
- Recovery: /home/telgenbuescher/backups/hlm-partial-tp-p29.5b-FDh4dm5u/real-reactivation-p298-Cqrg8IWQ
- Correction commit: 02aab749677d0f1d90db66d3abd052fc06d7667c
- Dashboard PID: 2083730
- Temporary write protection: removed.
- REAL write configuration: enabled.
- Dashboard health: PASS.
- Trading source changes: NONE.
- CLI test orders: NONE.
- Operational acceptance: PENDING.

## P30 — Individually bound partial TP terminal filtering — 2027-01-01

- Protocol authority: GLOBAL V1.0.7 / HLM V5.9.
- Mode: CONTROLLED / MANUAL_CLI / DEV_ONLY.
- Incident: DOGEUSDT, trade generation 155. After the primary partial TP filled, the secondary exchange-active partial TP repeatedly disappeared from the chart.
- Root cause: the final canonical chart filter applied a shared partial TP lifecycle retirement decision before the existing individual order terminal decision.
- Evidence: recorded backend overlay rows, order bindings, REST observations and frontend HTTP/removal diagnostics; full session reconstructed with explicit lifecycle test preconditions.
- Correction: refine one existing condition in `dashboard/research_charts/hlm_hedge_overlay_exclusivity_v1.py`, preserving individual terminal and order-binding verification for canonical REAL partial TP overlays.
- Production baseline recovery commit: `34969082bee02bf058e641159c0d15022b0c4a8f`.
- Functional correction commit: `6f2bfe48d82bdd60d908d1c75fb569721d42c49b`.
- Recovery branch: `dev/hlm-partial-tp-diagnostics-20270101`.
- Recovery tag: `HLM_PARTIAL_TP_TERMINAL_QA_PENDING_20270101`.
- Original production SHA256: `f24ae2748b223bc49af33267da13ec319bf03c646c8d5984b80cdf2bc82fe26e`.
- Verified candidate SHA256: `f4377d3c603b1dfcdc43428741fac3bb011af0fbaab40e090705cce4e026351d`.
- Technical QA: original defect reproduced; corrected candidate passed 20 functional checks, including independent terminal states, preserved payload and updated price, terminal and invalid binding removal, shared direction filter, position and re-hedge preservation.
- QA scope: isolated original functions; no exchange simulation, no REAL orders, no complete LONG/SHORT trading integration test.
- Recovery publication: two-commit chain, incremental bundle and remote branch/tag verified.
- Recovery directory: `/home/telgenbuescher/backups/hlm-partial-tp-p29.5b-FDh4dm5u/p306-terminal-correction-1CF9fXTU`.
- Publication evidence: `p308c-publication-uYjfrC5x/publication-evidence.txt`.
- Previous P29 correction preserved. Trading logic, state machine and frontend unchanged.
- Production source unchanged. No service restart or exchange requests performed.
- Status: TECHNICAL_QA_PASSED / RECOVERY_PUBLISHED / DEPLOYMENT_PENDING / REAL_ACCEPTANCE_PENDING.

## P30.10 — Protected production deployment — 2027-01-01

- Protocol: GLOBAL V1.0.7 / HLM V5.9.
- Deployment approval: operator granted.
- Deployment timestamp: 2027-01-01T12:11:11Z.
- Correction commit: `6f2bfe48d82bdd60d908d1c75fb569721d42c49b`.
- Recovery tag: `HLM_PARTIAL_TP_TERMINAL_QA_PENDING_20270101`.
- Installed file: `dashboard/research_charts/hlm_hedge_overlay_exclusivity_v1.py`.
- Installed SHA256: `f4377d3c603b1dfcdc43428741fac3bb011af0fbaab40e090705cce4e026351d`.
- Pre-deployment safety: fresh DOGEUSDT REST observations confirmed both positions flat and zero open orders. Other managed trades absent per operator confirmation.
- Dashboard controlled stop/start: PID 2083730 replaced by PID 2373848.
- Collector continuity verified: PID 3688358, original process start unchanged.
- Dashboard health: HTTP 200.
- Effective temporary protection: HLM_LIVE_REAL_WRITES=0 and HLM_LIVE_USER_REAL_ARMED=0.
- Deployment recovery: `/home/telgenbuescher/backups/hlm-partial-tp-p29.5b-FDh4dm5u/p306-terminal-correction-1CF9fXTU/p3010d-deployment-8I1kQ9Ks`.
- Original production source, candidate, protection configuration and deployment evidence preserved and verified.
- No trading logic, state machine or frontend changes. No exchange write requests during deployment verification.
- Status: PRODUCTION_DEPLOYMENT_PASS / REAL_WRITE_PROTECTED / REAL_ACCEPTANCE_PENDING.

## P31.3B — Isolated direction correction

- UTC: 2027-01-01T13:13:36Z
- Branch: hlm-v2
- Baseline HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f
- Recovery directory: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj
- Classification: QA_PENDING
- Production source: unchanged
- Direction regression: 8/8 PASS
- Functional integration: pending
- Remote publication: pending
- Deployment: not authorized
- Operator acceptance: pending
- Recovery: verified original files under /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/before; restoration requires separate authorization.

## P31.4A — Direction correction QA checkpoint

- UTC: 2027-01-01T13:37:10Z
- Protocol: GLOBAL V1.0.7 / HLM V5.9.
- Mode: CONTROLLED / MANUAL_CLI / ISOLATED_QA.
- Branch: hlm-v2.
- Canonical baseline HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f.
- Root cause: missing submit body side defaulted to Buy,
  incorrectly resolving SHORT-primary partial TP as Buy/1.
- Correction: use explicit body direction only when side
  is supplied; otherwise use the existing leg mapping.
- Scope: dashboard/research_charts/hlm_live_partial_tp_bind_v1.py.
- Original SHA256: e5777ca2bede190135f7a6ab6009e8474df9654f890ea0fa540828850d74a82a.
- Candidate SHA256: b2a90459ac923d2dc4364af6f4ea8afafeacc0d78826c38d721023d714468c9d.
- Direction checks: 8/8 PASS.
- Resolver checks: 30/30 PASS.
- Pending intent checks: 34/34 PASS.
- Session persistence checks: 14/14 PASS.
- Integrated binding and persistence: 24/24 PASS.
- Additional chart checks: 6/6 PASS.
- Total targeted checks: 116/116 PASS.
- Existing regression suite: 18/20 PASS.
- Same two failures on baseline and candidate.
- New regressions: none observed.
- Earlier QA fixture failures preserved in recovery evidence.
- Chart workspace and exchange snapshots simulated.
- Actual binding, resolver, persistence and finalizer used.
- Independent external verification: pending.
- Browser and REAL acceptance: pending.
- Production source: unchanged.
- Production deployment: not authorized.
- Exchange requests during QA: none.
- Service restart during QA: none.
- Recovery root: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj.
- Final QA evidence: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/chart-binding-retry-a0uXs9Re.
- Recovery checkpoint: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/deployment-ready-H5QLzl4I.
- Commit/tag/remote publication: pending.
- Restoration: verified original source preserved;
  production restoration requires operator authorization.
- Status: TECHNICAL_QA_PASS / DEPLOYMENT_APPROVAL_PENDING.


## P31.5A — Verified protected production deployment

- Verification UTC: 2027-01-01T13:48:31Z.
- Protocol: GLOBAL V1.0.7 / HLM V5.9.
- Mode: CONTROLLED / MANUAL_CLI.
- Operator deployment approval: granted.
- Canonical branch: hlm-v2.
- Canonical HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f.
- Installed file: dashboard/research_charts/hlm_live_partial_tp_bind_v1.py.
- Original SHA256: e5777ca2bede190135f7a6ab6009e8474df9654f890ea0fa540828850d74a82a.
- Installed SHA256: b2a90459ac923d2dc4364af6f4ea8afafeacc0d78826c38d721023d714468c9d.
- Technical QA: 116 targeted checks passed.
- Existing regression suite: 18/20; two unchanged baseline failures.
- Previous dashboard shutdown: timeout; old process terminated by systemd.
- Current dashboard PID: 2946716.
- Direct health endpoint: 127.0.0.1:3000/api/health.
- Health: healthy; API, cache and circuit breaker OK.
- Port 8080 redirect was not an application failure.
- Collector PID: 3688358; original start time verified.
- DOGEUSDT positions flat and open orders zero.
- Other symbols: operator confirmation only.
- REAL_WRITES=0.
- REAL_ARMED=0.
- Coordinator enforcement=1.
- Original source recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/protected-deployment-HgsR0zng/source-before.py.
- Deployment recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/protected-deployment-HgsR0zng.
- Verification evidence: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/finalization-ZK65pIE9.
- Independent external verification: pending.
- Commit, recovery tag and remote publication: pending.
- REAL acceptance: pending.
- Status: PRODUCTION_DEPLOYMENT_PASS / REAL_WRITE_PROTECTED.


## P31.5B — Direction correction recovery publication

- UTC: 2027-01-01T13:50:45Z.
- Protocol: GLOBAL V1.0.7 / HLM V5.9.
- Mode: CONTROLLED / MANUAL_CLI.
- Canonical production HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f.
- Canonical production branch: hlm-v2.
- Recovery branch: dev/hlm-partial-tp-diagnostics-20270101.
- Recovery parent: 6f2bfe48d82bdd60d908d1c75fb569721d42c49b.
- Recovery commit: f8a60dd68ff3876bdbaaa9d3e3a85c743f1b3f49.
- Recovery tag: HLM_PARTIAL_TP_DIRECTION_QA_PENDING_20270101.
- Installed file: dashboard/research_charts/hlm_live_partial_tp_bind_v1.py.
- Original SHA256: e5777ca2bede190135f7a6ab6009e8474df9654f890ea0fa540828850d74a82a.
- Installed SHA256: b2a90459ac923d2dc4364af6f4ea8afafeacc0d78826c38d721023d714468c9d.
- Commit scope: one verified application source file.
- Remote branch and annotated tag verification: PASS.
- Canonical worktree status preserved.
- Production deployment: previously verified PASS.
- Technical QA: 116 targeted checks passed.
- Existing regression suite: 18/20; two unchanged baseline failures.
- Independent external verification: pending.
- Deployment recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/protected-deployment-HgsR0zng.
- Publication evidence: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/publication-OSDlOCAO.
- Original source retained for authorized restoration.
- Remote recovery register synchronization: pending.
- REAL acceptance: pending.


## P31.9A — Partial TP functional acceptance

- Date UTC: 2027-01-01T14:19:18Z.
- GLOBAL protocol: V1.0.7.
- HLM protocol: V5.9.
- Mode: CONTROLLED / MANUAL_CLI / DOCUMENTATION_ONLY.
- Operator functional acceptance: granted.
- Scope: independent partial TP order binding and amendment.
- Acceptance status: PARTIAL_TP_OPERATOR_ACCEPTED.
- REAL test symbol: DOGEUSDT.
- REAL test generation: 161.
- Primary strategy direction: SHORT.
- Primary SHORT quantity: 400 DOGE.
- LONG hedge quantity: 200 DOGE.
- Both partial TP orders: Sell / positionIdx=1.
- Both partial TP quantities: 100 DOGE.
- Primary order ID: 5b105fb8-fae0-4563-b06e-7a9c87250496.
- Secondary order ID: c0f457a9-a440-4e0a-8a37-0a75070c6611.
- Independent confirmed amendments: 6/6.
- Final primary trigger: 0.04670.
- Final secondary trigger: 0.04685.
- Both partial TP orders ended Deactivated.
- Neither partial TP order executed.
- Operator reported one incorrectly placed manual TP line.
- Exact attribution of that line remains unverified.
- Final exchange position quantities: LONG 0 / SHORT 0.
- Session retirement: confirmed by supplied audit.
- Following trade generation: 162.
- Following state: S0_IDLE.
- Following pending intent: none.
- Following order map: empty.
- Following active symbol registry: empty.

### Technical verification

- Technical QA: 116 targeted checks passed.
- Existing regression suite: 18/20.
- Two baseline failures unchanged.
- No additional application source changes.
- Independent external verification remains pending.
- Post-correction LONG REAL acceptance not newly established.
- Complete pending intent history not independently established.

### Accounting limitation

- Historical accounting incomplete: true.
- Exchange flat ledger residual archived: true.
- Terminal outcome: position_flat_externally.
- Historical LONG ledger residual: 200 DOGE.
- Historical SHORT ledger residual: 400 DOGE.
- Separate matching TG161 archive JSON not found.
- Historical residual evidence retained in session state.
- Complete accounting reconciliation not established.
- Root cause of missing accounting entries remains open.
- No accounting correction authorized in this checkpoint.

### Additional observations

- Slow dashboard requests and rate limits observed.
- Hedge trigger amendment rollback observed.
- No performance optimization performed.
- No claim of unrestricted trading-system acceptance.

### Source and recovery authority

- Canonical branch: hlm-v2.
- Canonical HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f.
- Installed source: dashboard/research_charts/hlm_live_partial_tp_bind_v1.py.
- Installed SHA256: b2a90459ac923d2dc4364af6f4ea8afafeacc0d78826c38d721023d714468c9d.
- Original SHA256: e5777ca2bede190135f7a6ab6009e8474df9654f890ea0fa540828850d74a82a.
- Recovery commit: f8a60dd68ff3876bdbaaa9d3e3a85c743f1b3f49.
- Recovery branch: dev/hlm-partial-tp-diagnostics-20270101.
- Existing recovery tag: HLM_PARTIAL_TP_DIRECTION_QA_PENDING_20270101.
- Previous recovery publication: verified.
- Previous remote register synchronization: verified.
- Previous register commit: 8abb525865faadfd64661e2b3f34c917af8a37dd.
- Reactivation recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/real-reactivation-9DmbmHat.
- Deployment recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/protected-deployment-HgsR0zng.
- Original source retained in deployment recovery.
- Final acceptance recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/final-acceptance-jHkLKGDG.
- Restoration requires separate operator authorization.
- Final acceptance publication: pending.

### Runtime

- REAL mode remains active.
- Coordinator enforcement remains active.
- Dashboard health: PASS.
- Dashboard PID: 2957934.
- Collector continuity: PASS.
- Service restart: none.
- Exchange write requests from this task: none.
- Trading state changes from this task: none.
- Further REAL operation remains under operator control.

## P32.6A — Entry symbol display acceptance

- UTC: 2027-01-02T12:14:39Z
- GLOBAL protocol: V1.0.7.
- HLM protocol: V5.9.
- Mode: CONTROLLED / MANUAL_CLI.
- Operator deployment approval: granted.
- Operator browser acceptance: granted.
- Scope: read-only display of current chart symbol in Entry panel.
- Symbol authority: existing focusSymbol().
- Isolated display tests: PASS.
- Tested symbols: DOGEUSDT, BTCUSDT, SOLUSDT, ETHUSDT.
- Empty symbol display: PASS.
- JavaScript syntax: PASS.
- Browser acceptance: XAUUSDT displayed correctly.
- Initial browser display issue resolved after cache-disabled reload.
- Installed source verification: PASS.
- Canonical branch: hlm-v2.
- Canonical HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f.
- JavaScript source: dashboard/static/js/research/hlm_hedge_manager_v1.js.
- JavaScript SHA256: 4d3950c6313615268bf4594c8534cd79479d3751ff376b0958a0b72c458fa1bb.
- HTML source: dashboard/templates/research_charts.html.
- HTML SHA256: c034e6a6ba1217dee5798a057b1794ad6ff3f12beb6d7f00112425ee96a9820e.
- Development recovery: /home/telgenbuescher/backups/hlm-p325a-entry-symbol-TEL2QhcH.
- Deployment recovery: /home/telgenbuescher/backups/hlm-p325a-entry-symbol-TEL2QhcH/deployment-G2RLK8kO.
- Final acceptance evidence: /home/telgenbuescher/backups/hlm-p325a-entry-symbol-TEL2QhcH/final-acceptance-raCjkGP9.
- Dashboard PID: 2957934.
- Dashboard health: PASS.
- Backend changes: none.
- Trading logic changes: none.
- Additional guards: none.
- Service restart: none.
- REAL tests: none.
- Full multi-symbol trading qualification: not performed.
- Independent external verification: not performed.
- Functional status: OPERATOR_ACCEPTED.
- GitHub publication: pending final publication checkpoint.


### P32.6B — Recovery publication

- Source recovery commit: 6d93481f50dca99353debd75e53763a3d579e865.
- Recovery branch: dev/hlm-entry-symbol-20270102.
- Recovery tag: HLM_ENTRY_SYMBOL_ACCEPTED_20270102.
- Recovery tag object: 5ac1f8cb99fc4885de0a7dec5b29741d72c72a8f.
- Publication evidence: /home/telgenbuescher/backups/hlm-p325a-entry-symbol-TEL2QhcH/publication-jaCOYd2b.
- Remote verification: required after push.
- Production branch remains unchanged.
- No additional application changes.

