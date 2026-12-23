# HLM_V2_LONG_TG58 — BE phase persist (DEV_VERIFIED)

**Status:** `TG58_DEV_VERIFIED_FINALIZATION_COMPLETE`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · DEV_VERIFIED_FINALIZATION  
**Parent / pre-change recovery:** `44a27613` · tag `HLM_V2_LONG_TG58_BE_PHASE_PERSIST_PRECHANGE_RECOVERY_20261223`  
**Independent QA:** `TG58_INDEPENDENT_DEV_VERIFIED` · `01_TG58_FINAL_INDEPENDENT_DEV_VERIFIED.md`  
**RCA:** `hedge_line_manager_v1/reports/log_audit_TG58_20261223/00_TG58_BE_OVERLAY_REGRESSION_RCA.md`  
**Ownership audit:** `HLM_V2_TG58_MINIMAL_BE_PHASE_PERSIST_QA_PENDING_20261223/01_TG58_BE_FIELD_OWNERSHIP_AUDIT.md`

## Runtime (exactly 1 line vs `44a27613`)

| File | Δ | SHA256 |
|------|---|--------|
| `hlm_live_real_worker_bridge_v1.py` | +1 (`dynamic_exits_armed` in `_P1HFG_WORKER_OWNED_SESSION_KEYS`) | `65e9399b8467acd1c34ffc22439501e8ad9731ac74d5e185de43a14177cd6a17` |

All other runtime modules byte-identical to TG57 `44a27613`.

## Tests

**30 passed** mandatory final QA batch (TG58×7, TG55×3, TG56×4, TG57×16). No exchange writes.

## Remaining risks

See `01_TG58_FINAL_INDEPENDENT_DEV_VERIFIED.md`.

## Deploy manifest

`manifests/tg58_one_file_runtime.sha256` — byte-deploy **on top of** current TG57 production stack (bridge only).