# TG60 Independent Verification

- **Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED / DEV_ONLY /
  INDEPENDENT_VERIFICATION / READ_ONLY
- **Baseline:** TG59 `0ed4835a` · **Candidate:** prod working tree
  `dashboard/static/js/research/hlm_hedge_manager_v1.js`
- **Verdict:** `TG60_INDEPENDENT_DEV_VERIFIED`

## 1. Diff scope

`git diff --numstat` baseline→candidate: **+6/−2, one file only**
(`hlm_hedge_manager_v1.js`). SHA256 baseline
`5e304355…` → candidate `23744822…`. Hunks: merge-noting in
`noteHlmStatePushApplied` (:4270), SSE early-return removed in
`shouldApplyIncomingRealState` (:4288), poll note in `refreshRealState`
(:4506). Scope proof: every other file tracked in `0ed4835a` is
byte-identical in the working tree (all TG55–TG59-deployed backend files,
`research_charts.js`, pool code) — pools, candles, indicators, backend and
trading logic untouched; no timer/frequency changes (file contains none in diff).

## 2. Baseline reproduction & correction (independent probe)

Own slice-eval probe (`/tmp/tg60_independent_probe.js`, 26 checks, 0 failures)
against both versions:

- **Baseline defect reproduced:** poll-applied rev101 (never noted) → stale
  SSE rev100 seq2 **accepted** (`true`) → temporary stale prices — the TG63
  alternation mechanism.
- **Candidate:** same stale SSE **rejected** (`false`); legit SSE rev102
  accepted; equal-revision idempotent for both sources; TG regression
  rejected; new-TG rev1 accepted (new session / removal); per-symbol store
  isolation (symbol switching); null-session fallback unchanged; SSE `seq`
  regression still rejected; poll note preserves last SSE `seq`.

## 3. Delayed overlay fetch / unchanged overlays

`loadOverlays` fetchGen guard and `syncOverlays` ID/fingerprint diff are in
`research_charts.js`, byte-identical to baseline. TG50 fetch-generation,
direct-push canonical-ID, P1 symbol-scoped, P2 trailing-poll, P3 drag-retry,
P4 confirmed-refresh and TG50 stale-rebase suites all PASS — delayed fetch
responses cannot restore older prices (fetchGen), unchanged lines are not
recreated (sync diff).

## 4. Suites executed

TG60 guard test + 8 overlay suites + `node --check`: **all PASS** (candidate's
own TG60 test independently re-run; results match checkpoint claims).

## 5. Legitimate visibility

Gate is synchronous before `applyRealStateBody`; every persist bumps
`state_revision` (or TG), so fills/amends/removals at higher revision apply
immediately on either producer (probe: rev102 SSE, rev1/TG6 poll accepted).
SSE reconnect: store is per-page-load (never reset); server `seq` is
process-monotonic, reconnect resumes above last noted seq — behaviour
unchanged from baseline.

## 6. Residual notes (non-blocking, pre-existing/baseline-equivalent)

- Poll bodies without a session note `null` revision/TG (merge overwrite),
  clearing monotonic memory. Practical impact ≈ nil: pushes behaved the same
  on baseline (seq-only gate), and concurrent poll responses are serialized
  by `_realStateInFlight`, so a stale poll response cannot land after a flat
  poll. Optional future hardening (not in TG60 scope): skip null fields in
  the poll note.
- `seq` persisting in the merge record means a dashboard-process restart
  (seq reset) leaves SSE gated until seq surpasses the old value — identical
  on baseline; poll path unaffected.

## 7. Pending (unchanged)

Browser/REAL trace acceptance (≥5 min, no per-overlay price alternation) by
operator after separate deploy approval. No commit/deploy/restart made in
this verification.

Final status: `TG60_INDEPENDENT_DEV_VERIFIED`
