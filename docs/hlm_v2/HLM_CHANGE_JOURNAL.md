# HLM CANONICAL CHANGE JOURNAL

Status: OPERATOR APPROVED — ACTIVE.

Operating protocol: HLM V5.6.
Global protocol: V1.0.4.

Authoritative production source:

`/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`

This journal is chronological and append-only.
Historical records must not be silently rewritten.

---

## TG76 — AMEND PARITY

Recorded UTC: 2026-12-27T09:33:03.833473+00:00

Status: QA_PENDING

### Production identity

- Branch: hlm-v2
- Git HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f
- Affected production originals verified against recovery archive.
- Candidate not deployed.
- Runtime identity after deployment: pending.

### Reported functional regressions

- SHORT hedge trigger amendment rejected.
- Initial SHORT TP chart drag not correctly routed.
- Existing LONG functionality must be preserved.

### Demonstrated causes

- S3_SHORT_CONFIRMED omitted from the existing
  coordinator trigger-amend state allowance.
- LONG-specific initial TP chart binding and routing,
  without equivalent SHORT profile handling.

The hypothesis that historical commit reuse contributed
to the regressions has not been independently established.

Additional SHORT TP persistence and drawing-identity
behavior requires functional verification.

### Approved candidate scope

1. src/hlm/core/trading_manager/coordinator_evaluate.py
2. dashboard/research_charts/hlm_live_real_exit_status_v1.py
3. dashboard/research_charts/hlm_live_preview_strategy_editable_v1.py
4. dashboard/static/js/research/hlm_hedge_manager_v1.js
5. dashboard/static/js/research/research_charts.js

No new productive modules.

### Recovery and candidate identity

Recovery archive:

`/home/telgenbuescher/backups/hlm-tg76-amend-WlWCDd9L`

Recovery manifest SHA256:

`faffaab57d8c64061298ce0b67238c89ecec6f3918b7a5f4548b22861338d836`

Patch SHA256:

`c13ce1f8926570b83367da6ca2e4a8c46083c9733ac1fbf016ca76f44c54c196`

Patch artifact:

`/home/telgenbuescher/backups/hlm-tg76-amend-WlWCDd9L/TG76_AMEND_PARITY_verified_format.patch`

### Verification evidence

- Recovery checksums: PASS.
- Isolated patch application: PASS.
- Python syntax: PASS.
- JavaScript syntax: PASS.
- Focused LONG frontend route regression: PASS.
- Focused SHORT frontend route regression: PASS.
- Full browser-to-exchange verification: not performed.

Backend attempts:

- Initial collection blocked by missing credential_factory source.
- Retest blocked by incorrect sandbox directory depth.
- Further retest blocked by missing stoch_signal_source.
- Latest retest: 39 passed, 1 failed, 1 skipped, 1 error.
- Latest test duration: 7.07 seconds.

Latest failing and erroring tests encountered the missing
pools+ob+delta_bot test dependency.

This is a test environment blocker.
Full functional verification remains incomplete.

Evidence directory:

`/tmp/hlm-tg76-backend-MQSjB2T3`

Latest backend log:

`/tmp/hlm-tg76-backend-MQSjB2T3/backend-regression-retest-03.log`

### Deployment and publication

- Production deployment: NOT APPROVED / NOT PERFORMED.
- Production trading source changes for TG76: NONE.
- Restart: NOT PERFORMED.
- Live exchange access during QA: NONE.
- Candidate commit: pending.
- Recovery tag publication: pending.
- Independent acceptance: pending.
- Operator REAL operational acceptance: pending.

### Next authorized step

Complete the isolated backend verification.

Verify SHORT and LONG amend parity, actual order
confirmation and chart authority without adding
unapproved productive code.

Obtain separate deployment approval after successful
verification.

---

## PROTOCOL V5.6 — DOCUMENTATION ACTIVATION

Recorded UTC: 2026-12-27T09:33:03.833473+00:00

Authorization: operator approved documentation correction.

- Existing HLM V5.5 protocol preserved.
- Section 26 added.
- Canonical Change Journal established.
- Global protocol unchanged.
- Trading logic unchanged.
- TG76 candidate unchanged.
- No restart.
- Git publication pending separate destination verification.

Documentation recovery archive:

`/home/telgenbuescher/backups/hlm-protocol-v56-4qprjhNT`

---

## TG76 — BACKEND VERIFICATION RETEST 04

Recorded UTC: 2026-12-27T09:36:19Z

- Research catalog prerequisite: PASS.
- Backend: 39 passed, 1 failed, 1 skipped, 1 error.
- Test duration: 7.17 seconds.
- Blocker: missing collector_health dependency.
- Skipped test: Node.js unavailable in sandbox.
- Production source unchanged.
- Candidate unchanged.
- Status: QA_PENDING.
- Previous journal append failed with IndentationError.

Evidence: /tmp/hlm-tg76-backend-MQSjB2T3/backend-regression-retest-04.log

8495c8ea0b08b5cd0dfd90c7571910e86f4d066db3704cb4ee7bf60cafe13135  /tmp/hlm-tg76-backend-MQSjB2T3/backend-regression-retest-04.log

---

## TG76 — VERIFICATION RETEST 05

Recorded UTC: 2026-12-27T09:38:04Z

- Previous P1 inventory used for filenames only.
- Additional source bytes taken from current production.
- Node.js included in isolated test environment.
- Production source unchanged.
- TG76 candidate unchanged.
- Status: QA_PENDING.

Exit code: 0

Prerequisite evidence:
aece09717ec3862a3d0917de449c03e514295340cef96b4efaf4073919abf359  /tmp/hlm-tg76-backend-MQSjB2T3/prerequisite-check-05.log

Functional test evidence:
066982d1b3dabf7c91e1d70067333b4cdf82e0b3f8b094b23c09c18142fa15f2  /tmp/hlm-tg76-backend-MQSjB2T3/backend-regression-retest-05.log

Final test summary:
..........................................                               [100%]
42 passed in 7.11s

---

## TG76 — FOCUSED TP PARITY

Recorded UTC: 2026-12-27T09:41:53Z

Test exit code: 0
Reusable isolated runner: /tmp/hlm-tg76-backend-MQSjB2T3/qa-exec.sh

b82234fe01bc9b2c10009abb4261815abacaf7b299ccef96cd4d8ae47ded231d  /tmp/hlm-tg76-backend-MQSjB2T3/qa-exec.sh
9a442fe5afc0a91e3b52af1ba4eaa235f9219ad58e3679cfcb70428d0c67acc0  /tmp/hlm-tg76-backend-MQSjB2T3/tg76-tp-parity-focused.log

Status: QA_PENDING.
Candidate and production source unchanged.
Operator transport verification remains pending.

---

## TG76 — SHORT OPERATOR TRANSPORT

Recorded UTC: 2026-12-27T09:45:01Z

Test exit code: 0
Test-only fixture: /tmp/hlm-tg76-backend-MQSjB2T3/checkout/dashboard/research_charts/tests/test_hlm_tg76_short_operator_transport_v1.py
Evidence: /tmp/hlm-tg76-backend-MQSjB2T3/tg76-short-operator-transport.log

40c3135fe1c9c6f12769c9201a431e471c7e2b3160fdbdf14e6bc1110e43a8fd  /tmp/hlm-tg76-backend-MQSjB2T3/checkout/dashboard/research_charts/tests/test_hlm_tg76_short_operator_transport_v1.py
befd585a706c1515c096b4b307c8f8c2d45a57fd7929b898d0c23371b272160d  /tmp/hlm-tg76-backend-MQSjB2T3/tg76-short-operator-transport.log

Production source unchanged.
TG76 candidate unchanged.
Status: QA_PENDING.

---

## TG76 — BASELINE PARITY CONCLUSION

Recorded UTC: 2026-12-27T09:53:42Z

Scope: Mirror existing LONG Initial TP and drag/amend behavior for SHORT.
Backend regression: 42 passed.
Coordinator/worker tests: 8 passed, 2 failed.
LONG and SHORT worker persistence: PASS.
SHORT repeated operator TP amend: PASS.

Both failed assertions concern invalid open-orders snapshot authorization.
Original LONG coordinator reproduces the same authorization result.
No TG76-specific divergence demonstrated by this scenario.
Existing baseline behavior preserved.
No additional guards or trading logic changes.

411e4a5e89f8d87a019d44f35253d838a36c499b1bed7f219ba1bb3802b1b16c  /tmp/hlm-tg76-backend-MQSjB2T3/tg76-coordinator-worker-parity.log
495df63b9a9c977e2879b04f6f89e5c2c0c2e5c040f74c8b3676cc744555511a  /tmp/hlm-tg76-backend-MQSjB2T3/tg76-baseline-final.log

Production source unchanged.
Candidate source unchanged.
Independent final acceptance remains pending.
Live browser/exchange acceptance not performed.
Deployment not authorized.
Status: QA_PENDING.

---

## TG77 — LOCAL QA PASS

Recorded UTC: 2026-12-27T11:32:01Z

Scope: Initial TP drag identity and LONG/SHORT retirement parity.

Baseline: 71/71 passed.
Candidate: 79/79 passed.
Frontend regression: PASS.
New regressions: 0.

Recovery package: /home/telgenbuescher/backups/hlm-tg77-verified-bopsUix6
Verified source patch: /home/telgenbuescher/backups/hlm-tg77-verified-bopsUix6/TG77_verified_source.patch
Patch applicability against current production source: PASS.

Six existing application source files changed in candidate only.
No exchange adapter or coordinator changes.
Historical test fixtures corrected without removing assertions.

Production source unchanged.
Production worktree contains historical uncommitted changes.
No production Git staging performed.
Independent review pending.
Deployment not authorized.
Status: LOCAL_QA_PASS.

---

## TG77 — OPERATOR-AUTHORIZED DEPLOYMENT

Recorded UTC: 2026-12-27T11:44:20Z

Operator confirmed exchange positions and open/conditional orders flat.
Operator authorized installation and dashboard.service restart.
Operator explicitly approved exception for pending independent review
and Git recovery finalization.

Local QA: baseline 71/71, candidate 79/79, frontend PASS.
Deployment and rollback rehearsal: PASS.
Deployment backup: /home/telgenbuescher/backups/hlm-tg77-deploy-zhcTXjTa
REAL configuration change: NOT AUTHORIZED.
New trade start: NOT AUTHORIZED.

---

## TG77 — PRODUCTION ACTIVATION VERIFIED

Recorded UTC: 2026-12-27T11:44:53Z

PID before: 1576643
PID after: 2028686

Candidate source integrity: PASS (6/6).
HTTP health: PASS.
HTTP frontend byte identity: PASS.
Service configuration unchanged.
Local session preflight after restart: PASS.

Rollback backup: /home/telgenbuescher/backups/hlm-tg77-deploy-zhcTXjTa
Independent verification and Git finalization remain pending.
Manual REAL trade acceptance remains pending.

---

## TG78 — PRODUCTION ACTIVATION

Recorded UTC: 2026-12-27T12:07:29Z

Focused candidate QA: 12/12 PASS.
First activation rolled back after configuration fingerprint mismatch.
Second activation uses static service configuration fingerprint.
No additional application source changes.

Recovery: /home/telgenbuescher/backups/hlm-tg78-deploy-NV8TQJX3
PID before: 2192652
PID after: 2194584

TG77 source integrity: PASS.
TG78 source integrity: PASS.
HTTP health: PASS.
Static service configuration: unchanged.
Local active/pending sessions: none detected.

Independent QA and Git finalization deferred with operator approval.
Real exchange acceptance pending.


---

## TG79 — SHORT CONDITIONAL CLOSE REST PRODUCTION ACTIVATION

Recorded UTC: 2026-12-27T15:06:00Z

Root cause:
Missing Sell / positionIdx 1 / reduce-only conditional dispatch
caused the TG86 Close Rest order to fall through to immediate
market-close execution.

Correction:
Mirror the existing canonical short-close conditional operation
for long-close conditional execution.

Scope: Four verified source files.
Focused regression QA: PASS.
Existing regression baseline: 27/27 PASS.
Existing regression candidate: 27/27 PASS.
Mock exchange rejection without market fallback: PASS.

Production activation: operator authorized.
Exchange flat state: manually confirmed by operator.
Recovery package: /home/telgenbuescher/backups/hlm-tg79-deploy-3s0T57vN

PID before: 2194584
PID after: 2526562

TG77 and TG78 source integrity: PASS.
Static service configuration: unchanged.
HTTP health: PASS.

Percentage calculation and trading strategy unchanged.
Independent QA and Git finalization deferred with operator approval.
Real exchange acceptance remains pending.


---

## TG80 — INITIAL TP DRAWING ID PRODUCTION ACTIVATION

Recorded UTC: 2026-12-27T15:41:36Z

Root cause: Initial TP resolver read drawing_id instead of
sim_drawing_id supplied by the existing chart collector.

Scope: one existing source file, three field references corrected.
Shared LONG and SHORT resolver retained.

Focused baseline defect reproduction: PASS.
Focused candidate QA: PASS.
Existing baseline regression QA: 46/46.
Existing candidate regression QA: 46/46.

Production activation: operator authorized.
Exchange flat state: manually confirmed by operator.
Recovery package: /home/telgenbuescher/backups/hlm-tg80-deploy-E3PxuPuc

PID before: 2526562
PID after: 2739130

HTTP health: PASS.
TG77: preserved except the explicitly authorized TG80 correction.
TG78 and TG79: unchanged.
Static service configuration: unchanged.
REAL configuration: unchanged.

Independent verification and Git finalization deferred
with explicit operator approval.
Manual REAL trade acceptance remains pending.



---

## TG81 — SHARED SHORT DYNAMIC BE TRIGGER ACTIVATION

Recorded UTC: 2026-12-27T16:05:58Z

Correction:
- Automatic Short TP and Long SL use the existing shared DL-007 BE price.
- Stored initial/stale prices no longer override automatic SHORT dynamic targets.
- Independent manual overrides preserved.
- LONG behavior unchanged.
- One application source file changed: +2/-10 lines.

QA:
- Focused baseline reproduction: PASS.
- Focused candidate verification: PASS.
- Existing regression tests: baseline 135 passed, candidate 135 passed.
- Seven identical historical TG77 failures remain documented.
- New TG81 regressions: zero.

Production activation: operator authorized.
Exchange flat state: manually confirmed by operator.
Recovery package: /home/telgenbuescher/backups/hlm-tg81-deploy-5VlXTi6w

PID before: 2739130
PID after: 2758493

TG77 through TG80 source integrity: PASS.
Static service configuration: unchanged.
HTTP health: PASS.

Independent verification and Git finalization remain pending.
REAL functional acceptance remains pending.
No new trade start requested.


---

## TG97 / TG100 - RECOVERY FINALIZATION

Recorded UTC: 2026-12-27T18:46:46Z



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

Recovery register commit: 76c82cedbe932877af69eb9c1f12e121c939377f
Recovery register remote verification: PASS.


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

---

## TG104 Intermediate Deployment

Recorded UTC: 2026-12-28T10:52:53Z

Status: INTERMEDIATE_DEPLOYMENT_COMPLETE

Recovery commit:
82f14607f85fd3bda348038affbba336a9c07d41

Recovery tag:
HLM_V2_TG104_DEV_RECOVERY_20261228

Pre-deployment recovery:
/home/telgenbuescher/backups/hlm-tg104-flexible-entry-l0FIyT19/pre-deployment-OTv6uhvo

Dashboard PID at documentation: 959138

- Two TG104 modules deployed and verified.
- Dashboard restart and health verification passed.
- TG103 excluded.
- Temporary exchange write protection active.
- No additional mock test series performed.
- Full duplicate-order safety acceptance pending.
- REAL activation not authorized.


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

## TG106 Intermediate Deployment

Recorded UTC: 2026-12-28T11:19:51Z

Status: INTERMEDIATE_DEPLOYMENT_COMPLETE

Recovery commit: 763a912ae1258d5584bed97eec04f213d7f5e539
Recovery tag: HLM_V2_TG106_DEV_RECOVERY_20261228
Pre-deployment recovery: /home/telgenbuescher/backups/hlm-tg106-persistence-FNUJT6Eq/implementation-EgQYLrrv/pre-deployment-wojCivt7

- Exact verified TG106 candidate installed.
- TG104 and TG97 source integrity verified.
- Previous dashboard PID: 959138
- Current dashboard PID: 981861
- Dashboard health HTTP 200.
- Exchange write protection verified active.
- TG103 excluded.
- Independent final safety acceptance pending.
- REAL activation not authorized by this deployment.

## TG107-TG109 Intermediate Deployment

Recorded UTC: 2026-12-28T13:11:41Z

Status: INTERMEDIATE_DEPLOYMENT_COMPLETE

Recovery commit: d06252c23e2ce3dac6940ea1d38009d919af51d1
Recovery tag: HLM_V2_TG107_TG108_TG109_DEV_RECOVERY_20261228
Pre-deployment recovery: /home/telgenbuescher/backups/hlm-tg109-price-format-WvUm5ynl/tg109-a-bI7FQwH3/github-recovery-cTneqMMq/pre-deployment-4EXxkriE

- Operator confirmed flat exchange state.
- TG107, TG108, TG109 and TG109-A installed.
- Exactly two approved source files replaced.
- Candidate and original recovery fingerprints verified.
- Previous dashboard PID: 1009393
- Current dashboard PID: 1612094
- Dashboard health HTTP 200.
- Temporary exchange write protection verified active.
- Existing REAL TEST configuration unchanged.
- TG103 excluded.
- Historical accounting and recovery findings remain open.
- Independent final acceptance remains incomplete.
- REAL activation not authorized.


## CHART_DRAWING_MANAGEMENT_V1 — P8

Recorded UTC: 2026-12-28T15:15:18Z

Status: TARGETED_ROUTING_VERIFIED / ACCEPTANCE_PENDING

Mode: CONTROLLED / MANUAL_CLI.
Operator approved revised routing correction.

Production branch: hlm-v2
Production HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f

Root cause:
- Generic HLM preview routing included ordinary drawing drags.
- Manual Long Box entry sync accepted ordinary drawing move events.

Approved correction:
- Restrict generic HLM preview routing to HLM assignment
  and existing drawing ownership or binding evidence.
- Restrict MLB entry sync to events containing entry_price.
- Preserve existing HLM special routes and safety gates.

Recovery directory:
/home/telgenbuescher/backups/hlm-drawing-routing-p8-060pqViv

Frontend original SHA256:
de27f9e3e4f4e04b904b0f439ea15e3e90df6d46d0b2eaadfdb6bbb6db2c4763

Frontend candidate SHA256:
48e25bdaf118b5b084f6417100c870601828a00c7367d690f25f6c3584d0fa8b

API original SHA256:
21582450c2c60f24e7045fdebb5ed51b892c49dec354c56e3c2ce41fd32308fb

API candidate SHA256:
1486edcb04eca2d1e9656c51f4ec676c61d49894c947b815790605e7b20ba691

Patch SHA256:
e1cc0e52b445ba0db2bb9f4b120e69f57f3f1812d6ba7db7db05737a6f17d334

Verification:
- Frontend isolated routing comparisons: 134 passed, 0 failed.
- Backend isolated routing comparisons: 29 passed, 0 failed.
- LONG/SHORT position entry routing preserved in tested scenarios.
- Normal drawing moves excluded from order synchronization.
- Existing HLM ownership exclusion preserved.
- JavaScript and Python syntax: PASS.
- Actual production originals: unchanged.
- Exchange access and actual exchange writes: none.

Backend evidence SHA256:
36e4366492f3c2cc7d8857d2556173a9b384d1e0f7e7b2fb0a9d793d2b38e434

Limitations:
- Focused routing verification, not independent acceptance.
- Full trading lifecycle and safety acceptance incomplete.
- Visual selection, style editing, dragging, timeframe changes
  and persistence still require operator verification.
- Deployment, restart and REAL activation not performed.
- Deployed runtime identity not yet established for candidate.
- Candidate commit, recovery tag and remote verification pending.

Next step:
Separate operator approval and production safety preflight
for controlled intermediate deployment and browser verification.


## CHART_DRAWING_MANAGEMENT_V1 — P9

Recorded retrospectively UTC: 2026-12-28T16:10:10Z

Status: INTERMEDIATE_DEPLOYMENT_COMPLETE / ACCEPTANCE_PENDING

- Two approved P8 routing correction files installed.
- Frontend SHA256:
  48e25bdaf118b5b084f6417100c870601828a00c7367d690f25f6c3584d0fa8b
- API SHA256:
  1486edcb04eca2d1e9656c51f4ec676c61d49894c947b815790605e7b20ba691
- Dashboard PID after deployment: 1791301.
- Dashboard health HTTP 200 reported.
- Exchange write protection verified active.
- No REAL activation.
- Live ordinary drawing test recorded no HLM preview requests.
- Horizontal-line move persistence and click reselection
  remain unresolved or incompletely verified.
- Full independent acceptance remains pending.


## CHART_DRAWING_MANAGEMENT_V1 — P10

Recorded retrospectively UTC: 2026-12-28T16:10:10Z

Status: ROOT_CAUSE_CONFIRMED

- Identical trendline anchors returned by backend for
  5m, 15m, 1h and 4h.
- Trendline visibility and timeframe scope preserved.
- Fractional logical indices passed directly to
  Lightweight Charts logicalToCoordinate returned numeric zero.
- Both trendline endpoints could collapse to the left edge.
- Defect localized to chart.js function xOf().
- Persistence, API and trading changes not required.


## CHART_DRAWING_MANAGEMENT_V1 — P11

Recorded UTC: 2026-12-28T16:10:10Z

Status: TARGETED_VERIFICATION_COMPLETE / QA_PENDING

Mode: CONTROLLED / MANUAL_CLI / DEV_ONLY.

Approved correction:
- Interpolate fractional logical indices between integer
  chart coordinates inside existing xOf().
- Preserve exact time and price anchors.
- Preserve existing null handling and fallback path.
- No new modules, synchronization or trading logic.

Original chart SHA256:
00b86049b6a551e90dc96acc766cfab808e978da447b8cfd6558ec1486cbf87b

Candidate chart SHA256:
824b08ce004c17165628db3d0460d415abac1a8fb37d3ce3d6d65cf02e73c992

Patch SHA256:
fbf08a2109b0823c58e62ddb3c78d91e61cb37ac36589ec81ce2b2336f428f96

Verification:
- Mathematical checks reported: 26 passed, 0 failed.
- Offline browser checks: 100 passed, 0 failed.
- Actual Lightweight Charts version: 4.2.3.
- Tested timeframes: 5m, 15m, 1h and 4h.
- Integer coordinate parity preserved.
- Fractional coordinate defect reproduced and corrected.
- Synthetic LONG/SHORT TP/SL price coordinates unchanged.
- No production changes or exchange access.

Recovery:
/home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3

Permanent browser evidence:
/home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3/p12-recovery-HXfVxOD3

Limitations:
- Synthetic candle data and extracted xOf() function.
- Full productive overlay integration not yet accepted.
- Complete LONG/SHORT lifecycle regression pending.
- Independent final acceptance pending.
- Operator visual acceptance pending.

Governance deviation:
- Required pre-development remote recovery tag was not
  demonstrated before P11 candidate creation.
- Exact original source was locally archived before patching.
- Subsequent recovery publication does not retroactively
  satisfy the pre-development tag requirement.


## CHART_DRAWING_MANAGEMENT_V1 — P12

Recorded UTC: 2026-12-28T16:10:10Z

Status: RECOVERY_PUBLICATION_AUTHORIZED / QA_PENDING

Operator authorized isolated recovery commit, tag, push
and remote verification.

Recovery parent:
251f0baa523ae764a02956a46265c5d2b241693e

Authorized remote:
git@github.com:telge1/100_50_hedge_bot.git

Recovery branch:
dev/chart-drawing-management-p11-20261228

Recovery tag:
HLM_CHART_DRAWING_P11_QA_PENDING_20261228

Scope:
- P11 chart.js candidate.
- Previously deployed P9 frontend and API source.
- Append-only change journal.

This entry records publication authorization, not a claim
that remote publication has already succeeded.

Production deployment requires separate approval.
REAL activation is not authorized.


## CHART_DRAWING_MANAGEMENT_V1 — P13

Recorded UTC: 2026-12-28T16:11:56Z

Status: INTERMEDIATE_DEPLOYMENT_COMPLETE / ACCEPTANCE_PENDING

Mode: CONTROLLED / MANUAL_CLI.

Operator explicitly approved intermediate deployment
without service restart or REAL activation.

Recovery commit:
54e0335fc11e4a9e90992b83df025922e976ff96

Recovery tag:
HLM_CHART_DRAWING_P11_QA_PENDING_20261228

Pre-deployment recovery:
/home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3/pre-deployment-tpxdGtHl

Installed chart.js SHA256:
824b08ce004c17165628db3d0460d415abac1a8fb37d3ce3d6d65cf02e73c992

- Exact approved chart.js candidate installed.
- Disk and HTTP-served chart source identical.
- Existing P9 frontend and API unchanged.
- Pane HTML and CSS unchanged.
- Dashboard PID unchanged: 1791301.
- Dashboard health endpoint successful.
- Exchange write protection verified active.
- No service restart.
- No exchange access performed by deployment.
- No REAL activation.
- Operator visual acceptance pending.
- Independent final acceptance pending.
- Complete LONG/SHORT lifecycle acceptance pending.
- P11 pre-development recovery-tag deviation remains recorded.


## CHART_DRAWING_MANAGEMENT_V1 — P14

Recorded UTC: 2026-12-28T16:18:13Z

Status: TRENDLINE_TIMEFRAME_OPERATOR_ACCEPTED

Operator confirmed:
"Ja, super. Die Trendlinie ist jetzt auf alle Timeframes zu sehen."

Acceptance scope:
- Trendline visibility across timeframes.
- Previously reported timeframe rendering defect resolved
  according to operator observation.

Supporting technical verification:
- Mathematical checks: 26 passed, 0 failed.
- Offline browser checks: 100 passed, 0 failed.
- Lightweight Charts version: 4.2.3.
- Production disk and HTTP source identity verified.

Installed chart.js SHA256:
824b08ce004c17165628db3d0460d415abac1a8fb37d3ce3d6d65cf02e73c992

Deployment recovery:
/home/telgenbuescher/backups/hlm-trendline-p11-QnwYeMt3/pre-deployment-tpxdGtHl

Previous recovery commit:
54e0335fc11e4a9e90992b83df025922e976ff96

Limitations:
- Operator acceptance applies to trendline timeframe visibility.
- Exact anchor preservation was technically tested but not
  separately confirmed by operator measurements.
- Persistence after server restart not established.
- Earlier horizontal-line movement and click-reselection
  findings remain open or incompletely verified.
- Full independent LONG/SHORT lifecycle acceptance pending.
- Previously documented pre-development recovery-tag
  deviation remains unresolved as a historical deviation.
- REAL activation not authorized.


## CHART_DRAWING_MANAGEMENT_V1 — P15

Recorded UTC: 2026-12-28T16:18:13Z

Status: DOCUMENTATION_FINALIZATION_AUTHORIZED

Mode: CONTROLLED / MANUAL_CLI / DOCUMENTATION_ONLY.

Operator approved final documentation and GitHub recovery
publication without additional functional changes.

Authorized recovery branch:
dev/chart-drawing-management-p11-20261228

Recovery tag:
HLM_CHART_DRAWING_P11_OPERATOR_ACCEPTED_20261228

Classification:
TRENDLINE_TIMEFRAME_OPERATOR_ACCEPTED
OVERALL_HLM_QA_PENDING

No functional source changes authorized.
No service restart authorized.
No exchange access authorized.
No REAL activation authorized.
