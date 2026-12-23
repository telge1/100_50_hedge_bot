# TG57 — Simplified Price Authority: Independent Final QA (READ_ONLY)

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**, HLM
  Master_Prompt **V5**. Mode: CONTROLLED / DEV_ONLY / INDEPENDENT_VERIFICATION / READ_ONLY.
- **Baseline:** `5e6ac3d1`. **Candidate:** TG57 worktree, diff vs baseline =
  3 runtime files (**+163/−33**): `hlm_live_real_worker_bridge_v1.py`,
  `hlm_live_real_exit_lifecycle_v1.py`, `hlm_live_real_session_v1.py`
  (+ 2 test files, checkpoint dirs). Verified by independent probes
  (`/tmp/tg57_final_probe.py`, `/tmp/tg57_verify_probe.py`, `/tmp/tg57_probe.py`
  on clean baseline archive) + full suites. No functional changes by verifier.

## Blocking finding (Item 4 / Acceptance rule 2)

**Planner target contamination via `build_real_exit_levels` dynamic branch.**
The candidate changed the dynamic mapping to `override or confirmed_exit_price`.
But `build_real_exit_levels` is **not** a display function — both callers are
planner paths (`hlm_live_real_exit_lifecycle_v1.py:273` initial-TP sync,
`:353` dynamic BE sync feeding `plan_dynamic_be_exit_sync`), whose `_target()`
(`hlm_exit_sync_v1.py`) prefers `exit_levels` price over the calculated BE default.

Empirical probe (post-fill tick state: overrides cleared by
`clear_manual_overrides_on_confirmed_fill`, legs still at pre-fill drag prices
0.04951/0.04955, new BE to calculate 0.04890):

```
overrides after fill-clear: None
exit_levels (planner input): {'exit_phase': 'dynamic', 'long_tp_price': '0.04951', 'short_sl_price': '0.04955'}
```

Planner therefore targets the **stale pre-fill confirmed prices** instead of the
new BE; `prev.confirmed == target` → unchanged leg → applied revision advances →
`exit_revision_current` skip perpetuates. New relevant fills would **not** trigger
new BE orders (acceptance rule 2 violated; logic A broken). Baseline returned
`None` here → BE default used (TG59 evidence: BE writes 2 at 13:27:36Z).

The display single-source goal is already met without this change:
chart overlays use `append_real_be_exit_overlays` → `confirmed_exit_price`
(`hlm_live_real_be_exit_overlay_v1.py:212`), Trading Box/status uses
`enrich_real_exit_status_fields` → `confirmed_exit_price`. Minimal remedy:
revert the dynamic branch of `build_real_exit_levels` to override-only mapping
(baseline); no display change needed. (Candidate's simplified tests miss this
because they assert chart prices only **after** BE placement writes new confirmed.)

## Verified items

1. **Diff review:** All changes map to the approved plan (3-site owned-diff persist,
   `exit_legs` removed from WS-owned keys, closure owned set + UNSET-on-removal,
   projector removal). One deviation: the `build_real_exit_levels` change above —
   it conflates planner input with display and is the blocker.
2. **Baseline reproduction:** TG59 lost update reproduced on clean `5e6ac3d1`
   archive (`REPRODUCED: True`, ss wiped/lt kept); field-patch control intact.
3. **Display consumers:** Chart overlay (`append_real_be_exit_overlays`) and
   Trading Box (`enrich_real_exit_status_fields`) both read
   `confirmed_exit_price` = `exit_legs[leg]` exchange-confirmed pair — consistent
   in all probed states (dragged, post-fill-post-placement). Note: with the
   candidate's `build_real_exit_levels` change, planner != display after a fill
   (see blocker); the display paths themselves are confirmed-sourced.
4. **Planner/display separation:** ✘ **FAILED** — see Families/Blocker above.
   Post-fill probe returns stale confirmed as planner target.
5. **100-cycle scenario:** PASS at persistence layer (candidate entry points,
   simulated exchange confirmations): BE 0.04941 → drags 0.04951/0.04955 →
   100 cycles (stale WS rows, deduped repeated fill events, stale observations)
   intact → fill B → 0.04890 → ss drag 0.04910 sticks, lt untouched. (Scenario
   probe's legacy closure section superseded by item-7 probe on the real
   `_CLOSURE_SESSION_OWNED_KEYS`.)
6. **Four QA race interleavings:** ✔ ALL PASS now — patches contain only
   `order_authority`/`order_map`; override **and** confirmed survive in A–D.
7. **Three persistence sites (probed with real entry points):**
   - Early WS ingest delta: ✔ races pass (item 6).
   - Post-fill delta: ✔ concurrent drags survive (patch = `order_map` only);
     fill-clear UNSET works exactly when fill-cleared.
   - Closure delta: ✔ UNSET pops `exit_legs`/overrides/meta/`applied_exit_revision`;
     patch keys exactly the closure-owned set. Residual note: closure snapshot is
     taken immediately before `process_full_trade_be_closure_tick`, so the
     window is the closure processing itself (end-of-trade; acceptable).
8. **Ownership/nested/UNSET/generation:** WS-owned excludes `exit_legs`+overrides ✔;
   closure set includes them with correct UNSET semantics ✔; fill resets only on
   new applied ids ✔ (100-cycle probe); generation transitions tested via seed
   cycles in candidate suites (23 passed, below).
9. **Accounting whole-save (`hlm_worker_engine_v1.py:663,702`): DISPROVED as
   overwrite risk.** Probe of the exact load→drag→save pattern:
   `save_real_session` raises `HlmSessionRevisionStaleError` (stale revision 16 <
   on-disk 17) because the operator mutate bumped the disk revision; the engine
   swallows it (`except Exception: pass`). Newer operator prices survive; the
   accounting write is simply dropped. No modification made.
10. **Projector removal:** ✔ Consumer-neutral. Remaining `chart_rollback`/
    `projection_*` references are preview/sim-drag paths (`api.py:3527`,
    `hlm_exit_service_v1.py:410`) that never consumed the REAL BE drag outcome;
    frontend JS references none of the removed keys. `projection_ok` now =
    `session_persist.ok` (truthful). Single-caller removal verified.
11. **Initial TP / Partial TP / Re-Hedge / Close Rest / accounting:** Diff touches
    none of those paths except planner `build_real_exit_levels` (blocker above,
    which also feeds initial-TP sync caller — same contamination class in dynamic
    phase only; initial branch unchanged). Suites pass at baseline rates (item 13).
12. **Regression suites (candidate):** TG57 minimal + TG57 simplified + TG55 + TG56:
    **23 passed**. TG53-lifetime + startup-diagnostics + WS-bridge + TG20-ingest +
    dynamic-BE-lifecycle + P6F-exit-sync: **passed** (in 51-pass battery below).
13. **Failure classification (all baseline-identical, verified on clean baseline
    archive/worktree at correct depth):**
    `test_fast_then_full_null_position_idx_applies_once`,
    `test_full_then_fast_null_position_idx`,
    `test_delayed_execution_stale_trade_generation_not_applied`,
    `test_native_hedge_amend_preflight_requires_confirmed_hedge`
    (monkeypatch target missing pre-existing),
    initial-TP `test_scenario_a/b`, p11d deferred ×5 — **7 failures in
    initial+p11d battery exist identically on `5e6ac3d1`**.
    Candidate battery totals: 51 passed / 4 failed (bridge-accounting set),
    11 passed / 7 failed (initial+p11d set) — each failure reproduced on baseline.
14. **Isolation:** Candidate diff = 3 bridge/lifecycle/session files + tests +
    checkpoints. No frontend, no SHORT PRIMARY paths, no production writes by
    verifier (probes isolated in tmp stores; temp baseline worktrees removed).

## Remaining risks

- **Blocker (must fix):** `build_real_exit_levels` dynamic confirmed-fallback
  poisons planner targets after fills (new BE orders would not be submitted).
  One-branch revert to override-only mapping restores baseline planner semantics;
  display remains confirmed-sourced via overlay/status paths. Add a regression
  test: post-fill pre-placement `build_real_exit_levels` must return BE-default
  targets (None prices), not stale confirmed.
- Closure owned set includes `exit_legs`: a drag landing *during* closure
  processing would be replaced — end-of-trade only, accepted residual.
- Accounting whole-save drops its write when racing (safe, but accounting
  evidence update is lost in that rare interleave; pre-existing behaviour).

## Verdict

`TG57_VERIFICATION_BLOCKED`

Persistence redesign (items 5–9) is verified correct and regression-clean, but
the `build_real_exit_levels` change breaks mandatory fill→BE behaviour
(items 4 + acceptance rule 2) — empirically demonstrated. STOP — no changes made,
awaiting operator decision (suggested one-branch remedy above).
