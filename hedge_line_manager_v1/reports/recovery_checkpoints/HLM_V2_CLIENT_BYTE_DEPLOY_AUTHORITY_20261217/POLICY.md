# HLM V2 client byte-deploy authority policy (2026-12-17)

Implements Path B: alternate deploy lineage in `hlm_canonical_deployment_preflight_v1.py` only.

- Integration byte-deploy semantics unchanged unless `--v2-client-byte-deploy` is set.
- No deployment override exit-zero on blocked preflight.
- Canonical byte-deploy preflight does not inspect execution faults; DISARMED operational snapshot is separate (pre phase, V2 client only).
- Production approval is an operator-authored JSON file; the tool validates binding to candidate, manifest, and checkpoint SHA256 only.

Example reference checkpoint: `HLM_V2_PREVIEW_MUTATION_LIFECYCLE_CORRECTION_20261217` (candidate `edd9c8ec`, QA_PENDING).