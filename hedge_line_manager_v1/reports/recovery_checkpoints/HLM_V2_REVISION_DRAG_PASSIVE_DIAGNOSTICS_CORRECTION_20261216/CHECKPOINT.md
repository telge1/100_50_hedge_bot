# HLM V2 revision + drag passive diagnostics — PM correction round

| Field | Value |
|-------|--------|
| Pre-correction tag | `recovery-pre-hlm-v2-revision-drag-passive-diag-correction-20261216T194500Z` → `070b7120` |
| Parent implementation | `5ebe326c` |
| Branch | `feature/hlm-modular-v2-v1` |
| Production | Not modified |

## Correction scope

- Remove lifecycle API exports for revision trace bridging
- Trace-gate diagnostic-only work; restore bare `sendJson` in drag chain
- Request payload diag at dispatch boundary; HTTP response at caller post-await
- Accurate HTTP status / interaction_corr fields
- Production Node tests on trace client + HM lifecycle