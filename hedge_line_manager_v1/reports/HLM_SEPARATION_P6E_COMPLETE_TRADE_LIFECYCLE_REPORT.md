# HLM Separation P6E — Complete Trade Lifecycle Acceptance Report

**Baseline:** `39cc123c` (P6D)  
**Verdict:** **READY** (mandatory fake-exchange acceptance gates §1–§8)  
**Tag:** `HLM_SEPARATION_P6E_COMPLETE_TRADE_LIFECYCLE_ACCEPTANCE_VERIFIED` — eligible after this report and scoped checkpoint commit.  
**Production REAL:** not claimed; all paths use mock exchange / harness.

---

## Mandatory gates

| Gate | Status | Evidence |
|------|--------|----------|
| §1–§5 Prior P6E browser/API (CR-first, amends, exit, false-zero, race) | **FAKE_VERIFIED** | Preserved; `HLM_SEPARATION_P6E_FULL_BROWSER_E2E/p6e_full_browser_report.json`, API modules |
| §6 Same-process consecutive REAL trades (500 → 400, UI START only) | **FAKE_VERIFIED** | `recovery_checkpoints/HLM_SEPARATION_P6E_SAME_PROCESS_CONSECUTIVE/p6e_same_process_consecutive_report.json` (`verified: true`) |
| §7 SIM/REAL productive isolation matrix | **FAKE_VERIFIED** | `recovery_checkpoints/HLM_SEPARATION_P6E_SIM_REAL_ISOLATION/p6e_sim_real_isolation_matrix.json` (`verified: true`) |
| §8 Regression suite | **PASS** | See counts below |

---

## §6 — Same-process consecutive trade (highlights)

- **Process continuity:** PID **3943606** unchanged; `harness_root` `/tmp/hlm-p6e-s6-ppcgQo`, `user_data_dir` `/tmp/hlm-p6e-s6-ppcgQo/ud` start = end.
- **Trade 1:** UI START long **500**, hedge **250**, full CR-first lifecycle, authoritative flat, START gate cleared.
- **Trade 2 (same process):** UI prep/assign + UI START long **400**; hedge stop **200**, partial TP **100**, re-hedge **100**; **no order ID overlap** with trade 1; `trade_generation` advanced; trade 2 flat reconcile `real_session_active: false`.
- **Helpers (harness-only, non-START):** `after-flat-cleanup-for-next-real`, `prepare-consecutive-real-start`, simulated last price for trigger guards — no manual ledger wipe, no seeded `order_map`.

---

## §7 — SIM/REAL isolation (matrix)

Evidence file lists row-level checks: Manual SIM Lab entry/hedge/partial TP, canonical BE/fees/realized PnL/history, zero new exchange posts during SIM, REAL UI START with exchange writes, independent qty fields, REAL monitoring while on SIM tab, SIM reset preserving REAL session, REAL overlay/session restore after tab return.

---

## Regression counts (exact)

| Suite | Result |
|-------|--------|
| Canonical lifecycle bundle (`hlm_run_regression_bundle.sh`) | **424 passed**, **13 deselected** |
| P0–P5 + P3A + P6E API separation + coordinator shadow/enforcement (no duplicate browser pytest) | **79 passed** |
| §6 / §7 browser (node runners, not double-counted in pytest batch) | **2 verified** |
| F40 coordinator fixture | **Preserved** — classified test fixture issue, not a functional defect |

Logs: `recovery_checkpoints/HLM_SEPARATION_P6E_REGRESSION_BUNDLE.txt`, `recovery_checkpoints/HLM_SEPARATION_P6E_SEPARATION_AND_COORDINATOR.txt`.

Prior preserved browser evidence: `HLM_SEPARATION_P6E_FULL_BROWSER_E2E/` (×2 CR pointer amends).

---

## Master defect register

Authoritative: `HLM_MASTER_FORENSIC_DEFECT_REGISTER.md` (F01–F40 + **F41** Close Rest overlay parser omission).  
§13.9 updated for §6/§7 **FAKE_VERIFIED**. Open production-only items remain verification requirements, not fake-exchange failures.

---

## Scoped implementation notes (P6E)

- Close Rest overlay ID routing: `hlm_exit_service_v1._parse_exit_overlay_id` + `research_charts.js`.
- Harness: process identity, flat cleanup between trades, worker/long-fill enrichment, `workspace=` on flat reconcile for drawing release.
- Browser: `hlm_separation_p6e_same_process_consecutive_browser_e2e.mjs`, `hlm_separation_p6e_sim_real_isolation_browser_e2e.mjs`.

No coordinator weakening, no P7, no production deploy/restart.