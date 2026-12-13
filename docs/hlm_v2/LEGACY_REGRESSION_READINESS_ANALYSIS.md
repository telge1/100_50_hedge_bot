# HLM Modular V2 — legacy regression readiness analysis

**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`  
**Branch:** `feature/hlm-modular-v2-v1`  
**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Foundation:** `HLM_MODULAR_V2_PHASE1_FOUNDATION_CONDITIONALLY_ACCEPTED` (`936138ca`)

---

## Phase 1g.5 — Partial TP reuse regressions (LEG-REG-PTP-01–04 resolved)

**Scope:** Test-only corrections — **no** production Partial TP formulas, `_hedge_cycle_established`, or `partial_tp_manual_reuse_eligible` changes.

**Pre-change HEAD:** `0fe5a4c0` (functional 1g.4 @ `710892f5`).

### Reproduction (@ `0fe5a4c0`)

| Gate | Result |
|------|--------|
| `test_hlm_partial_tp_reuse_v1.py` | **4 failed, 6 passed** (PTP-01–04) |

### LEG-REG-PTP-01 — rule string

| Field | Value |
|-------|--------|
| **Expected (stale)** | `out.rule == "min(0.25*q0,remaining_short)"` |
| **Actual** | `min(0.25*q0,remaining_hedge)` |
| **Authority** | `hlm_live_qty_state_v1.py` partial TP cap after fill |
| **@ `599d08ef`** | Same `remaining_hedge` naming |
| **Classification** | **Obsolete test expectation** (direction-neutral hedge-leg terminology) |
| **Fix** | Rename test `test_reuse_caps_remaining_hedge_leg_after_fill`; assert `remaining_hedge` rule |

### LEG-REG-PTP-02 — trigger rejection reason

| Field | Value |
|-------|--------|
| **Expected (stale)** | `partial_tp_reuse_requires_down_trigger` |
| **Actual** | `partial_tp_reuse_requires_mirrored_trigger` |
| **Semantics** | LONG-primary manual reuse still requires **down** mirrored trigger; string encodes direction-aware contract |
| **@ `599d08ef`** | `mirrored_trigger` |
| **Classification** | **Obsolete test expectation** |
| **Fix** | `test_reuse_requires_mirrored_trigger_for_long_primary`; assert `mirrored_trigger` reason |

### LEG-REG-PTP-03 — zero hedge leg

| Field | Value |
|-------|--------|
| **Expected (stale)** | `no_remaining_short` |
| **Actual** | `no_remaining_hedge_leg` |
| **Classification** | **Obsolete test expectation** |
| **Fix** | `test_reuse_rejects_no_hedge_leg` |

### LEG-REG-PTP-04 — manual reuse eligibility / hedge cycle

| Field | Value |
|-------|--------|
| **Expected** | `partial_tp_manual_reuse_eligible(...)` → **True** |
| **Actual** | **False** — `partial_tp_fill_confirmed` false because `partial_tp_accounting_complete` requires `_hedge_cycle_established(lifecycle)` |
| **Path** | `hlm_central_state_snapshot_v1.py` — hedge fill evidence (`hedge_cum_filled_qty > 0` or `hedge_state` in filled states) |
| **Fixture gap** | Session had `hedge_close_25_fill_confirmed` + `first_tp_done` / `TP_FILLED` only — **no** established hedge cycle |
| **Classification** | **Incomplete test fixture** — not a production eligibility bypass |
| **Fix** | Add `hedge_state: HEDGE_FILLED`, `hedge_cum_filled_qty`, aligned `trade_generation` / `hedge_close_25_fill_confirmed_generation`; add `test_manual_reuse_ineligible_without_hedge_cycle` and `test_manual_reuse_ineligible_when_tp_in_flight` |
| **Isolation** | `coord_env`: `clear_position_authority_store()` + `clear_preview_read_cache()` (P5 pattern) |

### Safety verification (test assertions)

| Scenario | Result |
|----------|--------|
| Established hedge cycle + confirmed partial TP fill | Eligible helper **True** |
| No hedge cycle | `partial_tp_fill_confirmed` false → not eligible |
| `TP_ACTIVE` in-flight | `partial_tp_in_flight` → not eligible |
| Coordinator reuse S7 / deny in-flight | PASS (unchanged behavior) |
| F2 initial partial TP qty gates | PASS |

### Gates @ Phase 1g.5 commit

| Gate | Result |
|------|--------|
| `test_hlm_partial_tp_reuse_v1.py` | **12 passed** |
| P3 (10) + P1HC (9) + P5 (7) combined one process | **PASS** |
| Mandatory legacy bundle (62) + PTP same process | **74 passed** |
| Legacy bundle without `src` on `PYTHONPATH` | **62 passed** |
| `tests/hlm_v2/` | **155 passed** |
| Architecture / observability / hygiene | **40 passed** |
| `test_hlm_tg21_lifecycle_accounting_gate_v1.py` + worker hedge link | **11 passed** |

**Open legacy inventory:** **0** — `HLM_MODULAR_V2_KNOWN_LEGACY_REGRESSIONS_RESOLVED` (documented inventory only).

**Remaining blockers:** Phase 2 not approved; foundation acceptance unchanged; no REAL verification in this phase.

---

## Phase 1g.1 — P1HC mock readiness correction (LEG-REG-P1HC-01/02 resolved)

**Scope:** Test fixture / fake exchange boundary only — **no** production START authorization or `PRIVATE_READ_BLOCKED` changes.

### Root cause (confirmed @ `a77312ca`)

| Step | Finding |
|------|---------|
| Repro | `ready_for_start` false; `exchange_blockers: ["PRIVATE_READ_BLOCKED"]`; `private_authenticated: false` after `live_validate` despite `HLM_LIVE_READINESS_MOCK=1` |
| Mechanism | `HLM_LIVE_READINESS_MOCK` feeds **`build_readiness`** mock snapshot (`hlm_live_readiness_v1._mock_mode()`). **`live_validate`** FULL finalize calls **`attach_preflight_summary` → `build_real_preflight` → `private_read_status()`**, which requires `HLM_PRIVATE_READ_ENABLED=1` and credentials — independent of readiness mock. |
| After private-read stub | Validate-time **`MIN_NOTIONAL_OR_QTY_RULES`** appeared when `fetch_exchange_bundle` / public mark price drifted; fixed with **deterministic exchange bundle + reference price** in pytest boundary. |

### Correction

| Layer | Change |
|-------|--------|
| `hlm_p1hc_readiness_fixture_v1.py` | `explicit_private_read_success` / `explicit_private_read_failure`; `patch_p1hc_stable_preflight_boundary` (no network) |
| `test_hlm_p1hc_entry_only_preparation_v1.py` | Positive fixture stubs `private_read_status`; new negative tests: mock-flag-only (no bypass), explicit auth failure |
| Production | **Unchanged** — missing/failed private read remains fail-closed |

### Safety matrix (verified)

| Environment | Private authentication | Result |
|-------------|------------------------|--------|
| P1HC mock test + explicit success stub | Simulated success | `ready_for_start` true when other gates pass |
| P1HC mock test + explicit failure stub | Simulated failure | `PRIVATE_READ_BLOCKED`, START blocked |
| P1HC mock test, readiness mock only | Missing | `PRIVATE_READ_BLOCKED` — **no** implicit bypass |
| Production code path | N/A | Still requires real `private_read_status()` gate |

### Gates @ Phase 1g.1 commit

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **155 passed** |
| Mandatory legacy bundle | **62 passed** |
| P1HC-01/02 + safety tests | **PASS** |
| P5 isolated same-tick | **PASS** |

**Open legacy inventory:** **0** @ Phase 1g.5 — see `KNOWN_LEGACY_REGRESSION_BASELINE.md`.

---

## Phase 1g.4 — P3 order preparation regressions (LEG-REG-P3-01–04 resolved)

**Scope:** Test fixture + obsolete expectation updates only.

### P3-01 — order link contract

| Item | Evidence |
|------|----------|
| **Failure** | Expected `hlm-setup:` prefix; actual `h:e73941cf:929d07d9` |
| **Generator** | `prepare_sell_stop_market_conditional` → `hedge_line_order_link_id` → `setup_order_link_id` → `compact_order_link_id` (`hlm_order_ownership_v1.py`) |
| **Evolution** | Legacy verbose `hlm-setup:{sid}:{tag}` replaced by **≤36 char** compact `h:{setup_digest}:{tag_digest}` (Bybit limit + ownership via digest) |
| **Classification** | **Obsolete test expectation** |
| **Fix** | Assert `link == hedge_line_order_link_id(...)`, `is_compact_hlm_order_link`, `order_belongs_to_setup`, `resolve_tag_for_order_link == hedge-open-50`, body `orderLinkId` match |

### P3-02 / P3-03 / P3-04 — empty `action_lines` / `prepared_orders`

| Item | Evidence |
|------|----------|
| **Failure** | `action_lines: []` → no `prepared_orders`; IndexError / StopIteration |
| **Root cause** | Same as Phase 1g.3: `p3_env` used default **SIM** `drawing_lane`; REAL `collect_sim_hlines` filters **LIVE** lane only |
| **Not** | Missing confirmed position or TG25-style runtime defect — no action lines reached prepare pipeline |
| **Fix** | `_assign_live_hedge_line` (`drawing_lane="live"` + persist); `p3_env_base` / `p3_env` split; `force_refresh` on full prepare; negative `test_sim_lane_hedge_lines_excluded_from_live_prepare` |

### Verification (@ Phase 1g.4 commit)

| Gate | Result |
|------|--------|
| `test_hlm_live_p3_v1.py` | **10 passed** |
| P1HC (9) + P5 (7) + V2 (155) + legacy bundle (62) | **PASS** |

---

## Phase 1g.3 — P1HC full-hedge preparation (LEG-REG-P1HC-FH-01 resolved)

**Scope:** Test fixture only — **no** production `resolve_preparation_mode` or lane filter changes.

### Reproduced failure (@ `11dbdce2`)

| Field | Value |
|-------|--------|
| Test | `test_full_hedge_with_lines_still_requires_hedge` |
| Setup | Chart hline + `assign_hedge_action(..., hedge_open_50)` **without** `drawing_lane` |
| Expected | `preparation_mode == full_hedge` |
| Actual | `entry_only`; `action_lines == []` |
| @ `599d08ef` | Same test body (SIM-lane assign) — same misclassification if run against current prepare path |

### Authoritative classification

| Function | Role |
|----------|------|
| `resolve_preparation_mode` (`hlm_live_entry_preparation_v1.py`) | `PREP_AUTO` + `chart_hedge_line_count > 0` → `full_hedge`; else `entry_only` |
| `preparation_mode_from_preview` | Reads persisted `strategy.preparation_mode` on preview |
| `prepare_live_preview` (`hlm_live_transfer_v1.py`) | `collect_sim_hlines(..., active_setup_id=live_chart_setup_id(base))` → count |

### Input trace (root cause)

1. `assign_hedge_action` defaults `drawing_lane="sim"` → metadata `hedge_setup_id` **without** `-live`, owner SIM.
2. REAL prepare filters with **`live_chart_setup_id(registry)`** (`…-live`).
3. `hedge_line_visible_for_active_setup` → SIM lane **hidden** for LIVE active id (`hlm_setup_lane_v1.py`).
4. `chart_hedge_line_count == 0` → `resolve_preparation_mode` → **`entry_only`** (correct runtime behavior).

**Classification:** **Incomplete test fixture** — visual hedge line present but not in LIVE collect path.

### Correction

- `_live_hedge_hline` helper: `drawing_lane="live"` + `trigger_direction` (matches `test_hlm_separation_p0_real_prepare_independent_v1._hline`).
- Negative: `test_full_hedge_sim_lane_lines_classified_entry_only` documents SIM-lane filter.
- Safety: `test_full_hedge_private_auth_missing_does_not_change_mode` — `full_hedge` with `PRIVATE_READ_BLOCKED`, no START.

### Position Authority — future migration requirements (documentation only)

From Phase **1g.2** (`_CONFIRMED_STORE` in `hlm_position_authority_v1.py`): modular V2 / Phase 2 Position Authority work must explicitly verify:

- Per-test and per-session **process store isolation** (no cross-test stale leg qty).
- **Trade-generation**-scoped keys and invalidation on generation rollover.
- Stale snapshot handling vs REST/WS hints (no silent short-leg shrink).
- **Explicit state ownership** (single writer; no duplicate import-bindings bypassing mocks).
- Concurrent session behavior under `mutate_real_session`.
- Cache lifecycle: clear on session end, generation change, and pytest teardown.

No Position Authority code changes in Phase 1g.3.

---

## Phase 1g.2 — P5 coordinator test isolation (LEG-REG-P5-01 resolved)

**Scope:** Test fixture teardown only — **no** production coordinator or authorization changes.

### Reproduced sequence (@ `6215b6a0`)

| Run | Result |
|-----|--------|
| `test_isolated_tick_partial_tp_then_rehedge_same_tick` alone | **PASS** |
| `test_enforcement_blocks_hedge_submit_without_authorization` → isolated | **FAIL** (`tp_submit.called` false) |
| Full `test_hlm_trade_coordinator_p5_enforcement_v1.py` | **FAIL** (same) |
| Isolated → enforcement (reverse) | **PASS** |

### Root cause (proven)

1. **Process-scoped `_CONFIRMED_STORE`** in `hlm_position_authority_v1.py` — generation key `DOGEUSDT:p5-coord-live:1`.
2. `test_enforcement_blocks_hedge_submit_without_authorization` monkeypatched `hlm_hedge_cancel_position_confirm_v1.resolve_long_position_for_hedge_tick`, but `process_p1hfg_tick` calls **`hlm_position_authority_contract_v1`**’s **import-time binding** of the same function — patch did not apply to the productive path.
3. Real resolve ran with **accounting `short_qty=0`**, ingesting authority hints into `_CONFIRMED_STORE`.
4. Following test: `resolve_long_position_for_hedge_tick` + partial-TP path saw **stale short leg** → blocker `insufficient_short_for_tp` → `submit_tp_fn` never called.

### Correction

| Change | Purpose |
|--------|---------|
| P5 `env` fixture: `clear_position_authority_store()` + `clear_preview_read_cache()` before/after each test | Order-independent module runs |
| Enforcement test: patch `hlm_position_authority_contract_v1.resolve_long_position_for_hedge_tick` | Probe targets the import site used by ticks |

### Safety

Unauthorized hedge / partial-TP / re-hedge blocking tests unchanged. Coordinator enforcement remains **on** in P5 module. No exchange writes.

---

## Phase 1f — diagnostic snapshot (`a77312ca`)

**Mode:** Diagnostic only.

## 1. Executive verdict (Phase 1f)

The **eleven documented legacy failures** were **reproduced on HEAD `a77312ca`** with **no new failures** beyond the inventory. They **did not invalidate** Phase 1 modular calculator equivalence or the **62-test mandatory bundle** (all pass).

| Bucket | Failures | Dominant classification |
|--------|----------|-------------------------|
| P1HC entry-only | 2 | **Resolved Phase 1g.1** |
| P5 full module | 1 | **Resolved Phase 1g.2** (position authority store + patch site) |
| P3 LIVE-P3 | 4 | **Test fixture / obsolete expectations** + empty preview prepare path |
| Partial TP reuse | 4 | **Obsolete test expectations** (3) + **fixture vs tightened gate** (1) |

**None** of the eleven were proven **new V2 calculator regressions**.

Foundation verdict remains **`HLM_MODULAR_V2_PHASE1_FOUNDATION_CONDITIONALLY_ACCEPTED`** (nine legacy failures remain).

---

## 2. Preflight and regression gates (this run)

| Gate | Result |
|------|--------|
| Canonical V2 preflight | **PASS** |
| `tests/hlm_v2/` | **155 passed** |
| Mandatory legacy bundle (6 modules) | **62 passed** |
| New regressions vs Phase 1 foundation | **None** |

---

## 3. Per-failure evidence

### LEG-REG-P1HC-01 / P1HC-02 — entry-only `ready_for_start` — **RESOLVED (Phase 1g.1)**

See **Phase 1g.1** section above for correction and safety tests. Historical Phase 1f evidence retained below.

### LEG-REG-P1HC-01 / P1HC-02 — historical Phase 1f evidence

| Field | Value |
|-------|--------|
| **Tests** | `test_hlm_p1hc_entry_only_preparation_v1.py::test_entry_only_without_hedge_lines_ready[200|400]` |
| **Expected** | After `live_validate`, `validate_preview_doc(...)["ready_for_start"] is True` |
| **Actual** | `ready_for_start` is **False** |
| **Assertion** | `assert v["ready_for_start"] is True` → `assert False is True` |
| **Prior assertions** | Pass: `entry_valid`, `entry_only`, `preparation_mode == entry_only`, `action_lines == []`, sync **SYNCED** on prepare preview |
| **Isolation** | Fails **in isolation** (not collection-order flake) |
| **Reference @ `599d08ef`** | Test file exists; same structural flow documented as pre–1b.6 |

**Code path**

1. `sim_prepare_entry` → `live_prepare` (entry-only preview).
2. `live_validate` → `_finalize_preview_from_session` → readiness / preflight attachment.
3. `validate_preview_doc` computes `entry_ready` and `ready_for_start` (`hlm_live_service_v1.py`).

**Observed blocker (repro script @ HEAD)**

```json
{
  "ready_for_start": false,
  "entry_ready": false,
  "entry_valid": true,
  "hedge_valid": false,
  "entry_only": true,
  "exchange_blockers": ["PRIVATE_READ_BLOCKED"],
  "sync_after_validate": "SYNCED",
  "real_execution_armed": true
}
```

**Root cause (proven):** `live_validate` finalization sets `preview["exchange_preflight"]["private_authenticated"]` via `build_real_preflight` (`attach_preflight_summary` / `hlm_live_readiness_v1.py`). That flag is **false** when private read is not enabled, which adds **`PRIVATE_READ_BLOCKED`** to exchange blockers. `entry_ready` requires **empty** `exchange_blockers`, so **`ready_for_start` stays false** even with `HLM_LIVE_READINESS_MOCK=1` (mock applies to `build_readiness` snapshot path, not necessarily to preflight private-auth fields used at validate time).

**Runtime relevance:** Entry-only START path (P1HC). **Personally verified LONG-primary full-hedge** REAL baseline (`0bc51292`) is a **different preparation mode**; this failure does **not** directly assert a regression on that verified chain.

**Safety:** **Fail-closed** — START correctly withheld when preflight reports private read blocked. This is a **readiness contract gap** between test env and implementation, not evidence of unauthorized writes.

**Classification:** **Environment-dependent failure** / **test fixture defect** (mock does not stub private preflight for validate). Possible **actual runtime functional defect** if product intent is “entry-only + readiness mock ⇒ ready_for_start” without private read.

---

### LEG-REG-P5-01 — P5 same-tick full module — **RESOLVED (Phase 1g.2)**

See **Phase 1g.2** above. Historical Phase 1f evidence retained below.

### LEG-REG-P5-01 — historical Phase 1f evidence

| Field | Value |
|-------|--------|
| **Test** | `test_hlm_trade_coordinator_p5_enforcement_v1.py::test_isolated_tick_partial_tp_then_rehedge_same_tick` |
| **Expected** | `tp_submit.called` is **True** after `process_p1hfg_tick` |
| **Actual** | `tp_submit.called` is **False** when collected with full file |
| **Isolated run** | **PASS** |
| **Smallest failing sequence** | `test_enforcement_blocks_hedge_submit_without_authorization` **then** isolated test (also fails if only those two run) |
| **Without enforcement** | `test_s2` + `test_s4` + isolated → **PASS** |

**Code path:** `process_p1hfg_tick` → partial TP branch → `_coordinator_exchange_gate` / `submit_tp_fn` (`hlm_hedge_execution_v1.py` ~828–902).

**Enforcement test interaction:** `test_enforcement_blocks_hedge_submit_without_authorization` monkeypatches `exchange_snapshot_for_preview` (returns a minimal object **without** `.symbol`) and exercises coordinator **pending_intent** blocking on hedge open. Teardown restores patches, but a **subsequent test in the same pytest process** still sees **`tp_submit` not called**.

**Hypothesis (strong):** **Test isolation defect** — process-scoped coordinator / enforcement / import binding state, or incomplete restoration of patched dependencies used by lazy imports in `process_p1hfg_tick`, causes the partial-TP submit path to be skipped or coordinator-denied after the enforcement test runs. **Not reproduced** when enforcement test is run alone in a subprocess followed by manual tick (shell script passed).

**Runtime relevance:** Full hedge cycle after initial fill (TP + re-hedge). Relevant to coordinator enforcement but **binding gate** is isolated same-tick test (**PASS**).

**Safety:** Isolated gate passing argues against a **latent same-tick safety violation** in production; full-file failure is **test harness reliability**.

**Classification:** **Test isolation defect**.

---

### LEG-REG-P3-01 — `test_conditional_prepare_parameters` — **RESOLVED (Phase 1g.4)**

See Phase 1g.4. Historical Phase 1f evidence below.

### LEG-REG-P3-01 — historical Phase 1f evidence

| Field | Value |
|-------|--------|
| **Expected** | `"hlm-setup:" in out["order_link_id"]` |
| **Actual** | Order link id format `h:e73941cf:929d07d9` (logical link id) |
| **Path** | `prepare_sell_stop_market_conditional` → `hedge_line_order_link_id` / `build_hedge_action_order_link_id` |
| **@ `599d08ef`** | Test still expects `hlm-setup:` prefix |

**Classification:** **Obsolete test expectation** (order-link identity migration).

**Runtime relevance:** Order identity / REST payloads — important for production but **not** a numeric calculator defect.

---

### LEG-REG-P3-02 — **RESOLVED (Phase 1g.4)** — historical Phase 1f evidence

| Field | Value |
|-------|--------|
| **Expected** | `prev.get("prepared_orders")` non-empty |
| **Actual** | `prepared_orders` is **[]**; `action_lines` **[]** in diagnostic prepare |
| **Path** | `live_prepare` → preview assembly (workspace drawings → action lines → `rebuild_order_preparation`) |
| **Fixture note** | `p3_env` assigns hedge actions on drawings but diagnostic run shows **zero action_lines** in preview |

**Classification:** **Test fixture defect** and/or **runtime functional defect** in preview/drawing sync for P3 mock env (unresolved which dominates without `599d08ef` bisect). **Not** attributed to V2 `src/hlm` calculators.

---

### LEG-REG-P3-03 — **RESOLVED (Phase 1g.4)** — historical Phase 1f evidence

| Field | Value |
|-------|--------|
| **Expected** | `prev["action_lines"][0]` |
| **Actual** | `IndexError` — empty `action_lines` (same root as P3-02) |

**Classification:** **Test fixture / prepare pipeline** (dependent on P3-02).

---

### LEG-REG-P3-04 — **RESOLVED (Phase 1g.4)** — historical Phase 1f evidence

| Field | Value |
|-------|--------|
| **Expected** | Row in `prepared_orders` for `hedge_close_rest` with KI-003 error |
| **Actual** | `StopIteration` on empty `prepared_orders` |

**Classification:** Same as P3-02/03 — **prepare path / fixture**.

---

### LEG-REG-PTP-01 — **RESOLVED (Phase 1g.5)** — historical evidence

| Field | Value |
|-------|--------|
| **Expected** | `out.rule == "min(0.25*q0,remaining_short)"` |
| **Actual** | `min(0.25*q0,remaining_hedge)` |
| **@ `599d08ef` code** | Already uses `remaining_hedge` / `no_remaining_hedge_leg` naming |

**Classification:** **Obsolete test expectation** (direction-neutral hedge-leg naming).

---

### LEG-REG-PTP-02 — **RESOLVED (Phase 1g.5)** — historical evidence

| Field | Value |
|-------|--------|
| **Expected** | `partial_tp_reuse_requires_down_trigger` |
| **Actual** | `partial_tp_reuse_requires_mirrored_trigger` |
| **@ `599d08ef` code** | `mirrored_trigger` string |

**Classification:** **Obsolete test expectation**.

---

### LEG-REG-PTP-03 — **RESOLVED (Phase 1g.5)** — historical evidence

| Field | Value |
|-------|--------|
| **Expected** | `no_remaining_short` |
| **Actual** | `no_remaining_hedge_leg` |

**Classification:** **Obsolete test expectation**.

---

### LEG-REG-PTP-04 — **RESOLVED (Phase 1g.5)** — historical evidence

| Field | Value |
|-------|--------|
| **Expected** | `partial_tp_manual_reuse_eligible(...)` → **True** |
| **Actual** | **False** without hedge cycle establishment |
| **Path** | `partial_tp_fill_confirmed` → `partial_tp_accounting_complete` / `_hedge_cycle_established` (`hlm_central_state_snapshot_v1.py`) |
| **Fixture** | Incomplete — corrected with hedge fill fields; negatives added |

**Classification:** **Incomplete test fixture** (production gate confirmed on `599d08ef` lineage).

---

## 4. Test isolation findings (P5)

| Finding | Detail |
|---------|--------|
| Binding gate | Isolated node id **PASS** — use for coordinator same-tick regression |
| Full file | **FAIL** on isolated test when run after `test_enforcement_blocks_hedge_submit_without_authorization` |
| Minimal repro | 2-test sequence: enforcement → isolated (**FAIL** in ~0.12s) |
| `apply_hlm_test_isolation` | Sets `HLM_TRADE_COORDINATOR_ENFORCEMENT=0` then P5 `env` fixture sets it back to **1** per test |
| Shared mutable state | Suspected: coordinator enforcement / pending-intent / monkeypatch targets on `hlm_live_order_prepare_v1` and `hlm_hedge_cancel_position_confirm_v1` |

**Recommended next isolated task:** Reproduce with logging of `out["reason"]`, `lifecycle["blockers"]`, and `_coordinator_exchange_gate` denial in isolated test **after** enforcement (no production code change until operator approves).

---

## 5. Phase 2 readiness matrix

| Failure | REST read-only adapter | Private WS | Position authority | State machine | Order execution | Production integration |
|---------|------------------------|------------|--------------------|---------------|-----------------|------------------------|
| P1HC | Low block | Low | Low | Medium (preview validate) | **High** (entry-only START) | **High** for entry-only |
| P5-01 | None | None | Low | Low | Medium (harness only) | Low (isolated PASS) |
| P3-01 | Low (link id contract) | None | None | Low | Medium | Medium |
| P3-02–04 | None | None | None | Medium | **High** (prepare pipeline) | Medium |
| PTP-01–03 | None | None | None | Low | Low (strings only) | Low |
| PTP-04 | None | None | Low | Medium | Medium | Low |

**Read-only REST adapter (recommended first Phase 2 slice):** **Not blocked** by these eleven failures directly; adapter should **explicitly model** `private_authenticated` / preflight to avoid repeating P1HC-class gaps.

---

## 6. Prioritized corrective recommendations (do not implement without approval)

1. **P1HC / private preflight (P0 readiness):** Decide product rule: should `HLM_LIVE_READINESS_MOCK=1` imply `private_authenticated` for validate? If yes, align `build_real_preflight` / finalize path or test stub; if no, update test expectations to assert `PRIVATE_READ_BLOCKED` and document entry-only START requirements.
2. **P5 isolation (P1 harness):** Move enforcement monkeypatches to `research_charts.hlm_hedge_execution_v1.exchange_snapshot_for_preview` (lazy import site) or reset coordinator module state in fixture teardown; add regression that runs enforcement → isolated in one session.
3. **PTP-01–03 (P2 docs):** Update test expectations to `remaining_hedge` / `mirrored_trigger` / `no_remaining_hedge_leg` with inventory reference — **no formula change**.
4. **P3-01 (P2):** Update order-link assertion to logical id contract (`h:` prefix) or freeze legacy prefix behind explicit flag.
5. **P3-02–04 (P2):** Fix `p3_env` / `live_prepare` drawing sync so `action_lines` and `prepared_orders` populate; bisect against `599d08ef` for regression vs stale tests.
6. **PTP-04 (P3):** Extend test session with fields required by `_hedge_cycle_established` or document intentional tightening.

---

## 7. Foundation tag documentation (unchanged)

Do **not** rewrite tags. Known inconsistencies (from `PHASE_1_FINAL_ACCEPTANCE.md`):

- `recovery-hlm-modular-v2-phase1-foundation-accepted-dev-verified-20261213T210557ZZ` — **double `Z`**
- 1e.4 pre-tag `…T210500Z` vs dev-tag `…T210225Z` on adjacent commits

Conditional acceptance **unchanged**.

---

## 8. Remaining uncertainty

- Whether P3 empty `prepared_orders` fails on **`599d08ef`** with identical fixture (not bisected in this phase).
- Exact **module-level** variable responsible for P5 enforcement → isolated pollution (coordinator vs import binding).
- Whether P1HC behavior is **intentional fail-closed** for all entry-only mock tests or an oversight when mock readiness was added.

---

## 9. Recommended next isolated task

**Task:** P1HC readiness RCA commit scope — trace `live_validate` → `attach_preflight_summary` → `private_authenticated` with `HLM_LIVE_READINESS_MOCK=1` and document operator decision (fix implementation vs fix test). **No START bypass.**

---

## STOP

No corrective implementation in Phase 1f. Await operator approval before fixes or Phase 2.