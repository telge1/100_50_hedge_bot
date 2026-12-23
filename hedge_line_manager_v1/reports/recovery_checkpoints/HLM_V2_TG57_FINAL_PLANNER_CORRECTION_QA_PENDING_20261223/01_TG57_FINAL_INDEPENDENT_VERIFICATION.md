# TG57 — Final Independent Dev Verification (READ_ONLY)

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**, HLM
  Master_Prompt **V5**. Mode: CONTROLLED / DEV_ONLY / INDEPENDENT_VERIFICATION / READ_ONLY.
- **Baseline:** `5e6ac3d1`. **Candidate:** TG57 worktree after planner correction.
- Verifier made no functional changes, commits, deploys or exchange writes.
  Evidence: independent probes (`/tmp/tg57_planner_probe.py`,
  `/tmp/tg57_final_probe.py`, `/tmp/tg57_verify_probe.py`) + clean-baseline
  archive repro + suites below.

## Runtime hashes (SHA256, candidate working tree vs `5e6ac3d1` blob)

| File | Baseline `5e6ac3d1` | Candidate | Verdict |
|---|---|---|---|
| `dashboard/research_charts/hlm_live_real_exit_lifecycle_v1.py` | `9c2950c9e0d8b996241c2dbaea31f19a2b04e7b6c4cc494c56330f57295aa56c` | **identical** (`9c2950c9…`) | byte-identical ✔ (Item 1) |
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | `78091095343003ac1d3005a764d6f6f8abed795c124bd741bf05d966c639c081` | `ac913301575b06d8f75f5bbb2ae6ee7220c0fe481502632fc2a2812c103f263d` | persistence corrections ✔ |
| `dashboard/research_charts/hlm_live_real_session_v1.py` | `a6bfa9fbc327184f7d169185005d1bd57f837f6c991b43b80062a87a5c03c4ee` | `2b53ba29565f4252b15096d85ed9a46d3a031d15d522052b2c520ca0f54da86c` | projector removal only ✔ |

Diff vs baseline: **2 runtime files, +147/−29** (+ 3 test files, checkpoint dirs).
Bridge diff is the previously QA-verified persistence set (fresh-reload WS replay
without `exit_legs`, post-fill owned-diff + fill-only UNSET, closure owned-diff +
UNSET-on-removal) — re-verified functionally below (Item 2/8).

## Findings per item

3. **Blocking planner scenario reproduced/fixed at the real entry point:**
   Independent probe drives the actual planner entry
   `plan_real_dynamic_exit_sync` (`hlm_live_real_exit_lifecycle_v1.py:319`) in the
   exact post-fill state (overrides cleared by
   `clear_manual_overrides_on_confirmed_fill(["fillB-exec"])`, legs still at
   pre-fill drags 0.04951/0.04955, stale `applied_exit_revision`):
   - `exit_levels` = `{dynamic, long_tp_price: None, short_sl_price: None}`
     — no stale confirmed leaked into targets ✔
   - `prep.ok=True, skip=False`; DL-007 targets = **new BE** for both legs
     (raw BE calc from ledger `0.06220053` → DL-007 tradeable center `0.06221`) ✔
   - Previous QA counterexample now returns BE defaults (baseline behaviour restored
     by lifecycle byte-identity).
4. **Fill → new BE:** ✔ (above). Fill clears overrides only on new applied ids;
   planner then targets calculated BE, never previous confirmed.
5. **Rounding (0.04891 planner vs 0.04890 simulated confirmation class):** ✔
   Representation is correct by construction: calculated BE is a raw Decimal;
   DL-007 `tradeable_shared_be_price` normalizes the center to the tick grid
   (ceil: raw `0.06220053` → center `0.06221` at tick `0.00001`; nearest-tick
   rounding gives `0.06220` — both on-grid, DL-007 is authoritative for orders).
   Requested vs exchange-confirmed stay separate: `build_exit_leg_record` stores
   `requested_normalized_price` (planner instruction) and reconciles the actual
   trading-stop price into `confirmed/exchange_confirmed` — so a confirmation at
   0.04890 against a 0.04891 instruction is represented truthfully, never rewritten.
6. **Chart/Box retention pre-confirmation:** ✔ `confirmed_exit_price` returns the
   previous confirmed prices (0.04951/0.04955) in the post-fill pre-placement
   window (probe) — display changes only when the new confirmation is persisted.
7. **100-cycle stability + independent drags:** ✔ Candidate acceptance-scenario
   suite (`test_hlm_tg57_simplified_price_authority_v1.py`) + independent probes:
   BE placement, both-leg drags (both orders), 100 cycles with stale WS rows /
   deduped repeated fill events / stale observations intact; fill B reset,
   reversed-order drag sticks; no unintended writes in planner probe
   (`prepare_only` plans, executor untouched).
8. **Persistence races/fill resets/closure intact:** ✔ All 4 QA interleavings OK
   (patches carry only `order_authority`/`order_map`); post-fill delta preserves
   concurrent drags and UNSETs overrides only on fill-clear; closure UNSET pops
   legs/overrides/meta/revision. Accounting whole-save remains revision-guarded
   (disproved overwrite, prior QA).
9. **Suites:** TG57-minimal + TG57-simplified + TG57-planner-post-fill + TG55 +
   TG56 + TG53-lifetime + WS-bridge + TG20-ingest + dynamic-BE-lifecycle +
   P6F-exit-sync = **58 passed, 0 failed** (57 + planner regression 1/1).
   Broader battery failures from prior QA remain baseline-identical on `5e6ac3d1`.
10. **Isolation:** Diff confined to the 2 runtime files above; no frontend, no
    SHORT PRIMARY, no production paths. Verifier wrote only /tmp probes + this report.

## Remaining risks (non-blocking)

- Closure owned set includes `exit_legs`: a drag landing during closure
  processing itself (end-of-trade window) could be replaced — accepted residual.
- Accounting whole-save drops its own write when racing an operator mutate
  (safe direction; pre-existing).
- LIVE acceptance pending: operator TG59-shaped session (BE placement → both-leg
  drags → ≥5 min cycles → partial fill → re-drag → flat) still required before
  personally-verified status; automated pass ≠ REAL acceptance.

## Verdict

`TG57_FINAL_INDEPENDENT_DEV_VERIFIED`

Lifecycle file byte-identical to baseline (planner contamination removed),
persistence corrections intact and race-proven, fill→new-BE behaviour proven at
the real planner entry point, tick normalization correctly separates requested
vs exchange-confirmed prices. STOP — no changes made, awaiting operator decision
on commit/deploy (separate approvals).
