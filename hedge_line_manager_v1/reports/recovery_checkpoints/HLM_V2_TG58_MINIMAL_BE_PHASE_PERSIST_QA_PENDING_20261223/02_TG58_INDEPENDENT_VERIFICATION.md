# TG58 — Independent Dev Verification (READ_ONLY)

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**, HLM
  Master_Prompt **V5**. Mode: CONTROLLED / DEV_ONLY / INDEPENDENT_VERIFICATION / READ_ONLY.
- **Baseline:** `44a27613` (TG57 deployed). **Candidate:**
  `/home/telgenbuescher/projects/hlm-v2-tg58-minimal-be-phase-persist-wt-20261223`.
- Verifier: independent probes (`/tmp/tg58_overlay_probe_base.py` on clean
  `44a27613` archive, `/tmp/tg58_candidate_probe.py`, `/tmp/tg58_planner_probe.py`)
  + suites. No functional changes/commits/deploys/exchange writes.

## Exact runtime evidence

- **Diff vs `44a27613`: exactly 1 insertion, 1 file** — `"dynamic_exits_armed",`
  added to `_P1HFG_WORKER_OWNED_SESSION_KEYS` in
  `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` (Item 1 ✔).
  No other runtime change; frontend untouched; SHORT PRIMARY untouched (Item 11 ✔).
- **Candidate bridge SHA256:**
  `65e9399b8467acd1c34ffc22439501e8ad9731ac74d5e185de43a14177cd6a17`
  (baseline `44a27613` bridge: `ac913301575b06d8f75f5bbb2ae6ee7220c0fe481502632fc2a2812c103f263d`
  — identical to the TG57-verified candidate hash, confirming deployed TG57 lineage).

## Findings per item

2. **Baseline repro (TG61 failure on `44a27613`):** ✔ reproduced on clean archive:
   arm in-memory → owned-diff persist → disk `dynamic_exits_armed=None` →
   `append_real_be_exit_overlays` yields only `short_entry_real`; re-arm returns
   True again (production: 34 arm events). Whole-doc (TG56) pattern: flag `True`,
   kinds `combined_be/long_tp/short_entry_real/short_sl`.
3. **Full sequence, real entry points, no pre-seeded phase (candidate probe):**
   seed initial (no flag → no BE rows ✔) → `arm_dynamic_exits_on_session` on hedge
   fill → `_persist_owned_session_field_delta` (post-fill site) → disk reload:
   `dynamic_exits_armed=True` ✔ → `append_real_be_exit_overlays` (genuine path) ✔.
4. **Overlay existence/labels/styles/prices:** ✔
   - `combined_be`: price = BE center, `line_style='dashed'`, color #60a5fa,
     `metadata.draggable=False`
   - `long_tp`: price = confirmed leg price, solid #43a047, `metadata.draggable=True`
   - `short_sl`: price = confirmed leg price, solid #e53935, `metadata.draggable=True`
   Labels derive from kind/metadata in existing builders (unchanged code); prices
   track confirmed legs (probe: after drags, overlays show dragged prices).
5. **Independent draggability:** ✔ Both rows carry `metadata.draggable=True`;
   frontend (`hlm_hedge_manager_v1.js:5119`) binds drag by
   `draggable===true || metadata.draggable===true` (unchanged). Backend
   `execute_exit_drag` per-leg path unchanged (bind writes only the dragged leg —
   probe: other leg price/override untouched).
6. **100 worker cycles:** ✔ Probe: both drags (lt 0.04910 / ss 0.04895) + flag
   stable across 100 `_persist_ws_ingest_session_delta` cycles with stale WS rows;
   candidate suite `test_dynamic_phase_stable_100_ticks_with_manual_amend` passes.
7. **Subsequent fill → new BE:** ✔ Planner probe on candidate (lifecycle identical
   to deployed TG57): fill clears overrides, `plan_real_dynamic_exit_sync` targets
   new DL-007 BE (raw 0.06220053 → tradeable 0.06221) for both legs, exit_levels
   carry no stale target, chart retains previous confirmed until new confirmation.
   DL-007 tick normalization separates requested vs exchange-confirmed correctly
   (item 5 of TG57 final QA, re-verified).
8. **Generation/closure reset:** ✔ Clean-start construction sets
   `session["dynamic_exits_armed"]=False`
   (`hlm_live_real_clean_start_v1.py:295`) — new generation cannot stale-reactivate;
   closure owned-diff (now including the flag via tuple spread) pops
   legs/overrides/revision and candidate closure test passes. Observation (non-blocking):
   the real closure function does not itself write the flag False — disk flag stays
   True post-closure until clean-start reset, but with legs popped and flat
   quantities `append_real_be_exit_overlays` emits no BE rows; candidate closure
   test sets False explicitly. No stale reactivation path found.
9. **Ownership audit (`01_TG58_BE_FIELD_OWNERSHIP_AUDIT.md`):** ✔ Confirmed
   independently — grep of all `session_doc[...]`/`pop` writers in
   `hlm_live_real_exit_lifecycle_v1.py` yields exactly: `dynamic_exits_armed`
   (arm), `manual_exit_overrides`/`manual_exit_override_meta` (bind/clear),
   `exit_legs` (bind), `applied_exit_revision` (record). All accounted: flag now
   owned; overrides intentional non-owned paths (operator mutate, fill UNSET,
   closure UNSET); legs/revision via dedicated
   `_persist_exit_legs_and_applied_revision` + closure set. No other BE lifecycle
   field is missing from its persistence path.
10. **Suites:** TG58 + TG57-minimal + TG57-simplified + TG57-planner-post-fill +
    TG55 + TG56 = **30 passed, 0 failed**.
11. **Isolation:** Diff = 1 line in 1 bridge file (+ tests/checkpoints untracked).
    Production, frontend, SHORT PRIMARY unchanged by candidate and verifier.

## Remaining risks

- LIVE acceptance pending (operator): TG61-shaped session must show
  combined_be/long_tp/short_sl overlays live; automated pass ≠ REAL acceptance.
- Post-closure disk flag remains True until clean-start reset (benign: no legs,
  flat quantities → no rows; verified no reactivation path).
- Pre-existing baseline test failures outside this diff (documented in TG57 QA)
  unchanged.

## Verdict

`TG58_INDEPENDENT_DEV_VERIFIED`

Exactly one runtime line; TG61 failure reproduced on deployed baseline and fixed
through the genuine arm→persist→reload→overlay path with correct styles, prices
and draggability; 100-cycle stability, fill→new-BE and reset behaviour verified;
ownership audit confirmed complete. STOP — no changes made, awaiting operator
decision on commit/deploy (separate approvals).
