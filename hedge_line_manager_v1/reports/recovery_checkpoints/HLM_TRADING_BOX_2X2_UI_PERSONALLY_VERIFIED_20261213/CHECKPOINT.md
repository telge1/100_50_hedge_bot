# HLM Trading Box 2×2 UI — personally verified (2026-12-13)

**Binding freeze tag:** `HLM_TRADING_BOX_2X2_UI_PERSONALLY_VERIFIED_20261213`

**Functional candidate (frozen — do not retag):** `b066ab34f07feeb10d498b8a4d99d096b8897361`

**Scope:** Operator-confirmed Trading Box **2×2 card layout**, themed line cards, and prepared-local line management coherence on production **:3000** — UI/static only (`research_charts.html` + `research.css`). **Not** a REAL execution authorization.

## Preserved baselines (immutable)

| Role | Ref |
|------|-----|
| Line management personal verify | `HLM_LINE_MANAGEMENT_STALE_REVISION_GUARD_PERSONALLY_VERIFIED_20261213` → `263e6f3b` |
| 2×2 DISARMED static deploy | `HLM_TRADING_BOX_2X2_UI_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` → `b066ab34` |
| DLC core freeze | `HLM_DIRECT_LINE_COMMIT_PERSONALLY_VERIFIED_20261213` → `e6e32f6e` |
| REAL functional baseline (frozen) | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` |

## Production runtime @ personal verify (UI layer)

| MainPID | **1164514** (unchanged through UI static deploy) |
|---------|--------------------------------------------------|

### Cumulative lineage manifest

`deploy_runtime_production_cumulative_lineage.sha256` — **25 paths** (24 prior + `research.css`):

- **21 Python** HLM modules — byte-identical to line-management verify
- **HLM JS** (`hlm_hedge_manager_v1.js`, `research_charts.js`) — unchanged cache tokens
- **HTML** — `093ecb49159d228bfaadea5703e8c654da0997eb76fa2fa78d9d4ede46bbd830`
- **CSS** — `bbeb4d5a34e9c965350fd4bd347eac1cc48a8b94efc3981e6bf9aaa0dc195739`

## Operator confirmation

- Trading Box four cards in 2×2 grid (Open \| TP, Re-Hedge \| Close Rest)
- Prepared-local chart line drag + Trading Box price coherence (inherits `263e6f3b` lineage)

## REAL arming status

**BLOCKED** — see `evidence/real_arm_semantics_blocker.json`. Production persisted preview stores `close_rest_offset_pct: "0.9"` **without** `close_rest_offset_pct_semantics: signed_v2`; read-time legacy migration inverts to **-0.9** until a code fix stamps signed_v2 on prepare/START (out of scope for this freeze).

**`HLM_FINAL_REAL_ARMED_READY_FOR_PERSONAL_OPERATOR_TEST` was not issued.** Production remains DISARMED (`zz-hlm-unified-controlled-deploy-disarm.conf` active).

## Automated evidence

| Artifact | Content |
|----------|---------|
| `evidence/close_rest_focused_tests.txt` | 23 passed — signed parse + re-hedge qty amend path |
| `evidence/real_arm_semantics_blocker.json` | Production preview migration invert demonstration |