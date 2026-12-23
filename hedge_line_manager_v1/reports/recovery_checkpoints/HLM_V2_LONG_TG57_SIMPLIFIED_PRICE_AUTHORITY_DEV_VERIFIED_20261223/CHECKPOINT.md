# HLM_V2_LONG_TG57 — simplified price authority (DEV_VERIFIED)

**Status:** `TG57_DEV_VERIFIED_FINALIZATION_COMPLETE`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · DEV_VERIFIED_FINALIZATION  
**Parent / pre-change recovery:** `5e6ac3d14cf3e72fe4bfb35483a21b645ec96339` · tag `HLM_V2_LONG_TG56_BE_EXIT_PRICE_AUTHORITY_DEV_VERIFIED_20261223`  
**Independent QA:** `TG57_FINAL_INDEPENDENT_DEV_VERIFIED` · `HLM_V2_TG57_FINAL_PLANNER_CORRECTION_QA_PENDING_20261223/01_TG57_FINAL_INDEPENDENT_VERIFICATION.md`  
**RCA / architecture:** `HLM_V2_TG57_SIMPLIFIED_PRICE_AUTHORITY_QA_PENDING_20261223/01_TG57_SIMPLIFIED_PRICE_AUTHORITY_PLAN.md` (operator-approved plan copy)

## Runtime (exactly 2 files vs `5e6ac3d1`)

| File | Δ | SHA256 |
|------|---|--------|
| `hlm_live_real_worker_bridge_v1.py` | +147/−29 | `ac913301575b06d8f75f5bbb2ae6ee7220c0fe481502632fc2a2812c103f263d` |
| `hlm_live_real_session_v1.py` | projector removal on drag | `2b53ba29565f4252b15096d85ed9a46d3a031d15d522052b2c520ca0f54da86c` |
| `hlm_live_real_exit_lifecycle_v1.py` | **0** (byte-identical `9c2950c9…`) | unchanged vs baseline |

## Tests (finalization evidence)

**58 passed** (mandatory final QA batch, no exchange writes): TG57×3, TG56, UI2a, TG53-lifetime, TG34, dynamic BE lifecycle, P6F exit-sync.

**Baseline-identical failures (broader battery, unchanged on `5e6ac3d1`):**

- `test_hlm_tg28_b2_be_exit_drag_session_mutate_v1.py::test_exit_service_drag_success_follows_real_exit` (`0.0503` vs `0.05031`)

## Remaining risks (QA)

- Closure window concurrent drag (accepted residual).
- Accounting whole-save revision guard (pre-existing).
- LIVE operator acceptance not claimed from pytest alone.

## Deploy manifest

`manifests/tg57_two_file_runtime.sha256` — byte-deploy **on top of** current production TG53+TG55+TG56 stack (replace bridge + session module only).