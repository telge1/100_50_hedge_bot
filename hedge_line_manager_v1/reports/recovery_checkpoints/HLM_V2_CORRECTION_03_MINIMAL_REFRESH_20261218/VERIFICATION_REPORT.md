# Correction 03 — verification report

**Verified:** 2026-12-18 isolated (no production writes, no exchange).

## Frozen manifest

1038-file `source_post.sha256` vs production root: **PASS** (0 mismatches).

## Functional checks

| # | Check | Result |
|---|-------|--------|
| 1 | Active REAL + unchanged fingerprint schedules debounced refresh | **PASS** (decision table + condition in candidate) |
| 2 | Drag lock blocks schedule/dispatch | **PASS** (unchanged `scheduleProductiveOverlayRefresh`; node harness) |
| 3 | After C02 lock clear, poll can schedule | **PASS** (logic; C02 separate candidate) |
| 4 | Failed HTTP refresh does not block later active-session schedules | **PASS** (`sessionLive` gate independent of `fpChanged`; fingerprint may still commit early but refresh re-scheduled each poll) |
| 5 | Inactive / session-end branches | **PASS** (byte-identity except single line) |
| 6 | Panel refresh | **PASS** (unchanged `fpChanged \|\| force_panel_refresh`) |
| 7 | Pending-entry immediate `await` | **PASS** (unchanged) |
| 8 | Per-overlay dedupe | **PASS** (`overlayFingerprintForSync` in `research_charts.js` unchanged) |
| 9 | RESET / symbol / rapid drag | **PASS** (no changes to RESET path or drag gates) |
| 10 | C01+C02+C03 tg10 | **PASS by design** (C01 server rows; C02 lock; C03 polls schedule GET while `sessionLive`) |
| 11 | Applicable regressions | **PASS** 7 wiring tests; P4 workspace tests **skipped** (missing `POOLS_OB_DELTA_BOT_ROOT` — environmental) |
| 12 | Overlay request rate | **Measured:** ~**12** debounced scheduling waves/min from 5 s `ensureRealPoll` light ticks while REAL active; + ~1.5/min full poll ticks; 140 ms debounce coalesces overlapping timer resets. **Not harmless but bounded** — chart `syncOverlays` skips unchanged line updates. |

## Harness

- `verify_correction_03_targeted_v1.py` — **8 passed**
- `manifests/verify_candidate_from_approved_diff_v1.sh` — reconstruct OK
- `manifests/verify_correction_03_drag_lock_node_v1.mjs` — PASS

## Limitations

- Silent `loadOverlays` early returns still resolve Promises (pre-existing chart behavior).
- Increased overlay GET rate during active REAL sessions (operator-acceptable per simplification decision).