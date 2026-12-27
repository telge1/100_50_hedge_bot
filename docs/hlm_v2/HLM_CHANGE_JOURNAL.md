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
