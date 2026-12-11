# HLM V1 SHORT primary S3 — mock entry + initial LONG hedge

**Acceptance:** `HLM_V1_SHORT_PRIMARY_S3_ENTRY_INITIAL_HEDGE_MOCK_VERIFIED`  
**Branch:** `feature/hlm-short-s2-v1` (isolated worktree `hlm-p6-short-s2-dev`)  
**Baseline:** S2 `5bd78d3b` / `d94696e4`; frozen LONG REAL `0bc51292`; production read-only at task start `8019b0ed` (operator tree now `4cf812c8` — not modified by this task).

## Scope delivered (mock-only)

- SHORT primary `prepare_main_short_open` (market/limit, Sell, `positionIdx` 2).
- Initial LONG hedge via `prepare_buy_stop_market_conditional` (Buy, `positionIdx` 1, rising trigger).
- SHORT position authority (`CONFIRMED_SHORT_*`) and coordinator `S3_SHORT_CONFIRMED` / `ACTION_MAIN_SHORT_OPEN` / `ACTION_HEDGE_OPEN_50`.
- Direction-aware hedge qty (`net_initial_hedge_open_qty` with `primary_side=short`).
- Unsupported SHORT phases blocked (`SHORT_PRIMARY_UNSUPPORTED_PHASE`).
- `SHORT_PRIMARY_NOT_IMPLEMENTED` REAL START gate unchanged.
- Mock session `start_mock` SHORT entry path.

## Execution chain (mock)

1. `LiveMockSession.start_mock` → `prepare_main_short_open` → mock book place (`main_short_open`).
2. Fill entry → book `short_qty` (positionIdx 2).
3. `prepare_buy_stop_market_conditional` (`hedge_open_50`, up) → mock book place.
4. Fill hedge → book `long_qty` 50% hedge leg (positionIdx 1); ledger `apply_fill` direction-aware.

## Focused tests

- `test_hlm_short_primary_s3_entry_initial_hedge_mock_v1.py` (10 cases)
- `test_hlm_short_primary_s2_direction_foundation_v1.py` (regression)
- `test_hlm_main_long_open_intent_entry_fill_finalize_v1.py` (LONG regression)
- `test_hlm_central_state_snapshot_p3_v1.py` (snapshot regression)

## Remaining / risks

- LIVE preview SIM→LIVE lane filter can yield `entry_only` without manual rebind (tests inject SIM `action_lines`).
- `prepare_line_order` rising hedge may report `trigger_already_crossed` when live price snapshot disagrees with chart trigger (canonical prepare helpers are correct).
- Mock engine WS accounting for `MAIN_SHORT_OPEN` vs book qty may diverge until merge path fully attributes SHORT primary fills.
- No REAL session `execute_start` SHORT symmetry (intentionally gated by `SHORT_PRIMARY_NOT_IMPLEMENTED`).

## Recovery

- Pre-change tag: `recovery-pre-hlm-short-s3-entry-initial-hedge-20261211T1215Z`
- Post-S3 commit tag: (see git after push) `recovery-hlm-short-s3-entry-initial-hedge-mock-verified-20261211T1400Z`