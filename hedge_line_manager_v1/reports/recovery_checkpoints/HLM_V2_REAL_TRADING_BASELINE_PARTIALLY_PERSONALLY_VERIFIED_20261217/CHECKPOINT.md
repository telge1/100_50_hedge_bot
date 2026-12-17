# HLM V2 REAL trading baseline — partially personally verified (2026-12-17)

**Immutable annotated tag:** `HLM_V2_REAL_TRADING_BASELINE_PARTIALLY_PERSONALLY_VERIFIED_20261217`  
**Classification:** **PARTIAL** personal REAL acceptance — TG5 productive trade on production mixed runtime. **Not** full-chain or defect-free verification.

## Recovery authority (production runtime, not V2 Git HEAD)

| Field | Value |
|-------|--------|
| Production runtime root | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Production Git `HEAD` (informational only) | `4bcf1f15f0ed145a96aed9e695fbb1d696d34bd6` — branch `hlm-real-chart-sync-long-exit-cleanup` |
| **Authoritative byte identity** | SHA256 manifests in `manifests/` (verified **2026-12-17** against live production disk) |
| GOLDEN six-file Git objects | `b935c510d08abda68e96502cb530d5087a410a6a` (`HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217`) |
| Deploy manifest file SHA256 | `03716a82cee27d12c5f0db057e82592c534a79bf6620379174d2ff6aca2e5661` |
| Modular `src/hlm/` on production | 248 Python modules — manifest `production_modular_src_hlm.sha256` |
| Integration `dashboard/research_charts/hlm_*.py` | 274 modules — manifest `production_integration_research_charts_hlm.sha256` |

**Do not** treat `feature/hlm-modular-v2-v1` at `115dcd79` / `b98c002a` as this baseline. Those commits are **BLOCKED_UNVERIFIED** defect work (separate checkpoint).

## Personally verified REAL session (operator)

| Field | Value |
|-------|--------|
| Symbol | DOGEUSDT |
| Live setup | `hlm-dogeusdt-baee881d-live` |
| Trade generation | **5** |
| Date (UTC) | **2026-12-17** (~`11:43` REAL START window through dual-flat closure per operator + trace) |
| Direction | LONG PRIMARY |

## Preserved immutable baselines (unchanged)

| Tag | Role |
|-----|------|
| `HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217` | Six-path chart/preview mixed deploy (`b935c510`) |
| `HLM_V2_FULL_TRADING_CHAIN_OFFLINE_VERIFIED` | Offline nine-step chain (`abbb10a0` / integration at `02967df1`) |

## Evidence pointers (not in Git — no secrets, no live session JSON)

| Artifact | Location |
|----------|----------|
| TG5 fault / activation archive | `../HLM_V2_REAL_ACTIVATION_FAULT_ARCHIVE_20261217T1142Z/` |
| Sanitized execution trace summary | `SANITIZED_TG5_EXECUTION_EVIDENCE.md` |
| Production trace (read-only path) | `…/user_data/hlm_execution_trace_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_e2e_execution_trace.jsonl` |
| Ownership mixed deploy evidence | `../HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL/DEPLOY_EVIDENCE_20261217T1017Z.md` |
| Staged golden six bytes | `../HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL/deploy_artifacts/` |

## Recovery safety

- Restoring manifests reproduces **source bytes** only.
- **Never** automatically arm REAL, restore stale `hlm_live_real_exec_v1` session files, or submit orders.
- Operator must confirm exchange flat, disarm or re-arm explicitly, and run clean-start / RESET per policy.

See `RECOVERY_INSTRUCTIONS.md`.