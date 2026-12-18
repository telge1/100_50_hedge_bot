# HLM V2 chart recovery runtime — personally verified 2026-12-18

Recoverable production **source bytes** (1038 files). Not REAL trading verification.

## Verify bytes

```bash
cd recovery_runtime_20261218/source
sha256sum -c ../manifests/source_pre.sha256
```

## Missing production asset (documented, not repaired)

Template references `dashboard/static/js/research/dash_path_shim_v1.js` but file was **absent** on production at preservation time. See `manifests/preservation_notes.txt`.

## api.py

`dashboard/research_charts/api.py` preserved exactly (`8bd4dc1a24e4dfa8630b168b7952c335607a54569ab13d3fcdc051feab3e2c3f`). Provenance: UNRESOLVED (not replaced by historical candidate).

## Checkpoint

`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CHART_RECOVERY_PERSONALLY_VERIFIED_20261218/`
