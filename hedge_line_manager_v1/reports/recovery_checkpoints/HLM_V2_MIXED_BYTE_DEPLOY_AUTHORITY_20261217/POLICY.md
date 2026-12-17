# HLM V2 mixed byte-deploy authority policy (2026-12-17)

- Separate from `MODULAR_V2_CLIENT_BYTE_DEPLOY_v1` (three paths). Client-only allowlist unchanged.
- Activated only with `--v2-mixed-byte-deploy` on `hlm_canonical_deployment_preflight_v1.py`.
- **Immutable functional candidate:** `b935c510d08abda68e96502cb530d5087a410a6a` only.
- **Fixed six-path allowlist:** `MODULAR_V2_MIXED_BYTE_DEPLOY_v1` (two Python sync modules, live service, setup-reset helper, two JS modules, template).
- Mandatory `--deploy-verify-phase pre|post`, operator production approval JSON, checkpoint provenance, staged artifacts, and DISARMED operational safety (including explicit `HLM_LIVE_REAL_WRITES=0` and `HLM_LIVE_USER_REAL_ARMED=0` on running MainPID — unset is blocked).
- **Mandatory** `systemctl --user restart dashboard.service` after copying Python bytes; post phase verifies filesystem manifest (JS/HTML served checks unchanged).
- Sticky `last_execution_fault` alone does not block DISARMED mixed deploy when all other gates pass.
- No generic arbitrary-file deployment; no enforcement bypass.

Reference checkpoint: `HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL`.