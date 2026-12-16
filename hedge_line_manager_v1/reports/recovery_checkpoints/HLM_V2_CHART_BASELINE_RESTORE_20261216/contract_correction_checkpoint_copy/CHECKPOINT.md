# HLM V2 final contract correction (drag movement + epoch isolation + REAL path scope)

| Field | Value |
|-------|-------|
| Parent | `164d0b1bec3211bd31982b71d906956621cba16b` |
| Pre-tag | `recovery-pre-hlm-v2-contract-correction-20261216T1228Z` |

## Fixes

1. **Operator movement** — `operatorMovementDetected()` requires `operator_pointer_moved` from chart `drag_move` only (no release-price proxy).
2. **RESET epoch** — `shouldAcceptSetupResetEpochUpdate()` rejects older incoming epochs; per-symbol map only (no cross-symbol global fallback).
3. **REAL / pre-submit** — `orchestrateLivePreviewDragCommit()` applies consume/gates only when `disarmed: true`.

## Tests

- `hlm_live_preview_drag_productive_path_v1.test.js` (productive dispatch orchestration)
- Updated sync + dispatch unit tests
- Full `tests/hlm_v2/` + legacy bundle under `unshare -rn`