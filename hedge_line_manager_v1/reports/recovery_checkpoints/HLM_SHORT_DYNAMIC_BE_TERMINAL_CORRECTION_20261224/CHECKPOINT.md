# SHORT Dynamic BE Terminal Correction (§5.14) — QA_PENDING checkpoint

**Status:** `SHORT_DYNAMIC_BE_TERMINAL_CORRECTION_QA_PENDING` (Agent 3 implementation; no DEV_VERIFIED self-classification)
**Parent:** `02b02348` (BLOCKED_UNVERIFIED) · **Pre-recovery tag:** `recovery-pre-short-dynamic-be-terminal-correction-02b02348-20261224T0722Z` (remote-verified peel `02b02348`)
**Coordination:** §5.14 released @ `81c9b34` (`recovery-hlm-parallel-coordination-short-dynamic-be-terminal-20261224T0721Z`), Agent 4 `SHORT_DYNAMIC_BE_TERMINAL_COORDINATION_QA_PASS` @ diff `f7373c1d`
**Last DEV_VERIFIED baseline unchanged:** R22 `34d1e9b5`

## Root cause (confirmed)

`process_full_trade_be_closure_tick` dispatched on physical flatness only: for SHORT primary, short-flat/long-open (primary TP filled) hit the LONG preservation branch (pop `short_sl`), and long-flat/short-open (hedge SL filled) hit the DL007 branch with `closed_leg="long_tp"` on the remaining **primary**. Coordinator denial masked the second; semantics were wrong in both.

## Implementation (exactly 2 production files)

1. `dashboard/research_charts/hlm_live_full_trade_closure_v1.py` (+53/−~15): resolve existing `DirectionProfile` once per tick (`direction_profile_for_real`); role-based dispatch over unchanged physical `_closure_scenario` names (trace/test parity preserved). LONG: `long_tp`/`short_sl` unchanged (incl. legacy out keys/reason strings). SHORT: primary-TP fill → existing DL007 planner `closed_leg="short_tp"`, remaining LONG hedge only (idx1 Sell reduce-only, authoritative hedge qty); hedge-SL fill → pop only `long_sl`, preserve primary position + confirmed `short_tp` + manual override; never DL007 on primary. Fill evidence: `ws_confirmed_final` now also requires existing leg evidence generation/setup match (`_leg_evidence_current`); absent row preserves prior behavior. Both-flat cleanup, coordinator gate, executor submit, opening-write restrictions unchanged.
2. `dashboard/research_charts/hlm_direction_config_v1.py` (−1): remove stale `DYNAMIC_BE_EXIT_SYNC` from SHORT blocklist mirror (parity with `coordinator_direction.py`); `ENTRY_LIMIT_AMEND` remains blocked.

Frozen and untouched: cleanup tick/authorization (B1 initial-phase preserved; dynamic cleanup proven via existing fill evidence), worker bridge, evidence store, executor, BE calculator, all other files. No new engine/guards/stores/evidence synthesis. No TG59/TG60 port.

## Tests (exactly 2 files)

- `test_hlm_short_dynamic_be_shared_exit_sync_v1.py`: OM transport mock additively extended (`place_reduce_market_order`, settable position sizes); 4 new Category-B tests (`env_b`, enforcement ON after isolation, **no safety/business patches**): SHORT TP-fill → DL007 closes only LONG hedge through production executor/transport + both-flat owned cleanup with production fill-evidence recorders; SHORT hedge-SL fill preserves primary/`short_tp`/override (repeat-tick safe); LONG parity both directions; two consecutive re-hedge cycles (unique order-links per cycle via production `rehedge_cycle_gen` generation, stable/no-duplicate on retry, exactly one composite revision change per relevant fill). REST position authority via production `ingest_rest_reconcile`.
- `test_hlm_short_primary_s4a_direction_immutability_mock_v1.py`: only the stale `DYNAMIC_BE_EXIT_SYNC` expectation corrected (authorized; other safety assertions unchanged).

**TG59 investigation:** an apparent order-link collision across two simulated re-hedge cycles was traced to the test simulation omitting the production fill transition (`rehedge_cycle_gen += 1` in `process_rehedge_coordination_tick_v1` on confirmed rehedge fill; link generation `entry_gen + cycle`). With the transition represented, production mints distinct links. **No production collision; no STOP triggered.**

## Test isolation (all runs)

Every pytest invocation ran inside `unshare --user --map-root-user --net` with pre-run proof printed per invocation: only `lo` (127.0.0.1/8 + ::1/128 after `lo up`), IPv4 routes empty, IPv6 routes empty, no non-loopback interfaces → `ISOLATION_OK` (abort exit 3 otherwise). Fresh `HOME` (mktemp) per invocation; env per §5.14 (`PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH="src:$PWD/dashboard:$PWD"`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`, `HLM_LIVE_PREVIEW_ENABLED=1`, `POOLS_OB_DELTA_BOT_ROOT="$PWD/pools+ob+delta_bot"`); no real credentials; production sockets unreachable from fresh netns.

## Results

- **Category B:** `test_hlm_short_dynamic_be_shared_exit_sync_v1.py` — **7/7 passed** (3 pre-existing Category-A tests + 4 new Category-B tests).
- **Category A:** `--collect-only` inventory **281 tests** (195er bundle modules + TG56–TG58 files + TG57 planner + BE-overlay file + P1C 3 modules + Step-2 2 modules + `test_central_trading_manager_foundation.py` + LONG lifecycle/closure-authorization/dynamic-rehedge files): **280 passed, 1 failed**. The single failure (`test_hlm_dynamic_rehedge_v1.py::test_rehedge_fill_cancels_close_rest_plan`) is **pre-existing at baseline `02b02348`** (reproduced identically in a detached baseline worktree) and lies outside the mandatory §5.14 lists; not introduced by this correction.
  - P1C **9/9** (checkpoint count corrected: 9/9, not 11/11) · Step 2 **9/9** · persistence nodes green within TG56–TG58 files · BE-overlay **6/6** (Category-A probative value only) · coordinator parity test green · LONG closure/authorization parity green · S4A file green with corrected expectation.

## Rollback

Revert to pre-recovery tag peel `02b02348` (candidate) or R22 `34d1e9b5` (DEV_VERIFIED baseline). No production deployment; REAL start remains locked (`SHORT_PRIMARY_NOT_IMPLEMENTED` untouched).

**Canonical preflight:** SHORT isolated worktree is not the canonical `hlm-v2` root; commit performed under operator-authorized override for this specific §5.14 assignment (`HLM_CANONICAL_DEVELOPMENT_OVERRIDE=1`, reason cites operator assignment SHORT_DYNAMIC_BE_TERMINAL_CORRECTION_IMPLEMENTATION + coordination checkpoint `81c9b34`). No hook bypass (`--no-verify` not used); assignment-scope staged guard enforced via `HLM_ASSIGNMENT_SCOPE_FILE`.
