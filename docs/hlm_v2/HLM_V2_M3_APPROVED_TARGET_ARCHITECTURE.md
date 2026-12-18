# HLM V2 — M3 approved target architecture

**Document role:** Operator-approved **logical target architecture** for controlled M3 implementation.  
**Date:** 2026-12-18  
**Protocols:** Global Master Development Protocol **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **documentation only**.

**Functional status (explicit):** This document does **not** claim that the complete target architecture is already implemented, **DEV_VERIFIED**, or **personally REAL verified**. It records approved decisions for future implementation assignments. **No implementation is authorized** by this file alone (`Master_Prompt.md` — explicit operator approval of each bounded plan).

**STOP** — await independent documentation review and separate Git preservation approval before treating this document as a committed milestone.

---

## 1. Baseline and evidence references

| Role | Reference | Notes |
|------|-----------|--------|
| **Immutable production recovery bytes** | `b624027770272e868d131dd722fd29a9e4d2ddb8` | Functional baseline @ `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| **Architecture audit checkpoint** | `524a489cb034c14bdcb0e59af897ddc4ee8613f0` | M0–M1C audit complete |
| **M2 analysis checkpoint** | `e41928ac7cfdb16e209d854c34c9c3d642d1fece` | M2.1–M2.9 interface specs on disk |
| **Golden Chart baseline (historical)** | `b935c510d08abda68e96502cb530d5087a410a6a`, tag `HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217` | Functional reference for chart UX; **does not** replace production byte authority |
| **C01–C03 corrections** | Tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` | Partial TP overlay, native amend UI completion, minimal REAL overlay refresh |
| **Canonical development** | Branch `feature/hlm-modular-v2-v1`, worktree `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` | Sole authorized HLM development lineage |
| **M2 master index** | [PHASE_M2_COMPLETE_ARCHITECTURE_ANALYSIS_INDEX_20261218.md](PHASE_M2_COMPLETE_ARCHITECTURE_ANALYSIS_INDEX_20261218.md) | Cross-M2 discrepancies and preserved timings |
| **M3.1 business logic** | [PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md](PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md) | BL-01–BL-23 normative requirements |
| **Preserved runtime evidence** | TG11 trace analysis, Agent2 `LATENCY_CORRELATION_20261218.md` | Read-only RCA; not re-profiled in M3.1 |

**Consolidated source status:** `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — hybrid legacy dashboard + modular `src/hlm` until approved phased cutover (M0–M1C).

---

## 2. Approved architecture decisions (A01–A14)

| ID | Decision | Approved target responsibility | Existing productive implementation (baseline) |
|----|----------|--------------------------------|-----------------------------------------------|
| **A01** | Preserve existing V2 | Complete and **simplify** modular V2 in place | No V3, replacement app, parallel pipeline, or second execution stack |
| **A02** | Component boundaries | Logical components listed in §4; reuse productive code | Boundaries are **responsibilities**, not mandates for new classes/files/adapters |
| **A03** | Data ownership | Single semantic authority per domain (§5) | Preserve REST/WS precedence and qty distinctions until evidence-based approved change |
| **A04** | State Machine | One S0–S10 derivation; substates; non-linear allowed transitions | `snapshot_derive` + lifecycle merge + dashboard bridge (M2.3) |
| **A05** | Trading Manager | One coordinator/authorization path; multi-action worker ticks | `evaluate_trade_coordinator` / P1HFG gates — **not** harness-only pipeline as authority |
| **A06** | Trading business logic | BL-01–BL-23; quantity semantics in §7 | Productive formulas + known preview vs P1HFG basis gap (M2 index #2) |
| **A07** | Order Execution | Existing executor, order manager, confirm, bind, intent, gen | `HlmLiveRealExecutor`, `CentralOrderOperations`, `BybitOrderManager` (M2.6) |
| **A08** | Persistence | Existing REAL JSON session, atomic write, revision/gen locks | `hlm_live_*_store` + `src/hlm/persistence` (M2.7) |
| **A09** | Protected Chart and Trading Box | Frozen functional contracts; C01–C03 | `research_charts.js`, `hlm_hedge_manager_v1.js`, overlay compose (M2.8) |
| **A10** | Component logging | Per-component useful logs + **one** execution trace timeline | `hlm_execution_trace_v1`, `hlm.observability` (M2.9) |
| **A11** | Independent verification | Six verification levels per component (§9) | Reuse existing tests; no M3.1 test execution |
| **A12** | Legacy reduction | Incremental bridge removal only with equivalence proof | No bulk cleanup; idempotence ≠ safe removal |
| **A13** | Controlled implementation | Plan-first, scoped commits, tags, remote verify (§11) | CONTROLLED mode default |
| **A14** | Technical protection | Enforceable guards before M6 (§11); **not** implemented in M3.1 | Hooks/preflight exist; independence unproven until M6 |

---

## 3. Logical component diagram

Approved **logical** architecture (physical deployment remains dashboard worker + browser + exchange):

```mermaid
flowchart TB
  subgraph presentation["Presentation (protected)"]
    CH[Chart]
    TB[Trading Box]
    PRV[Preview]
  end

  subgraph coordination["Coordination"]
    TM[Trading Manager / Coordinator]
    SM[State Machine S0–S10]
  end

  subgraph strategy["Strategy components"]
    PE[Primary Entry]
    IT[Initial TP]
    HO[Hedge Open]
    PT[Partial TP]
    RH[Re-Hedge]
    CR[Close Rest]
    BE[Dynamic BE]
    TE[Trade Exit / completion]
  end

  subgraph execution["Execution plane"]
    OP[Order Preparation]
    OE[Order Execution]
    PI[Pending Intent / Ownership]
  end

  subgraph data["Data authorities"]
    EDA[Exchange Data Authority]
    ACC[Accounting]
    PA[Position evidence / PA store]
    PER[Persistence]
  end

  subgraph transport["Transport"]
    R[REST]
    WSP[Public WebSocket]
    WSV[Private WebSocket]
  end

  subgraph observability["Observability"]
    CL[Component Logging]
    TL[Central Main Trade Timeline / Execution Trace]
  end

  CH --> PRV
  TB --> PRV
  CH --> R
  TB --> R
  PRV --> TM
  TM --> SM
  TM --> PE & IT & HO & PT & RH & CR & BE & TE
  PE & IT & HO & PT & RH & CR & BE & TE --> OP
  OP --> OE
  OE --> R
  WSV --> PA
  WSV --> ACC
  R --> EDA
  EDA --> PA
  EDA --> SM
  ACC --> BE
  PA --> SM
  PA --> TM
  OE --> PER
  SM --> PER
  TM --> PER
  PRV --> PER
  CH --> PER
  TM --> CL
  OE --> CL
  WSV --> CL
  R --> CL
  CL --> TL
```

**Legend:** Arrows indicate **primary information flow**, not every call path. Productive hot path remains **worker tick + coordinator gates + dashboard execution modules** until modular cutover phases approve relocation.

---

## 4. Component responsibility matrix

| Logical component | Approved target responsibility | Existing productive owner (hybrid baseline) | M2 spec |
|-------------------|--------------------------------|--------------------------------------------|---------|
| **Public WebSocket** | Reference prices / public market data for chart context where used | REST-heavy hot path; public WS modules where wired | M2.1 |
| **Private WebSocket** | Private execution and position **events**; not sole order authority | `hlm_worker_ws_v1`, parsers, worker engine | M2.1 |
| **REST communication** | Exchange requests, transport, normalized responses | Bybit REST port + legacy OM wrappers | M2.1 |
| **Exchange Data Authority** | Fresh exchange bundles; instrument/positions/orders/wallet sections | `compose_exchange_snapshot`, snapshot readers | M2.2 |
| **Accounting** | Ledger economics, realized PnL, fees, funding for BE | Accounting apply in worker; modular ledger paths | M2.2, M2.5 |
| **State Machine** | Derived `hlm_main_state` S0–S10 + lifecycle substates | `snapshot_derive`, lifecycle merge | M2.3 |
| **Trading Manager** | Coordination, write authorization, pending intent | `hlm_trade_coordinator_v1`, gates | M2.4 |
| **Primary Entry** | Primary market/limit entry plans | MAIN_LONG_OPEN / short analog | M2.5 |
| **Initial TP** | Full primary TP until dynamic phase | Initial long TP sync, trading-stop prepare | M2.5 |
| **Hedge Open** | 50% primary hedge target | HEDGE_OPEN_50, conditional prepare | M2.5 |
| **Partial TP** | 50% of **executed hedge** qty | P1HFG + trading-stop partial | M2.5 |
| **Re-Hedge** | Restore toward 50% primary hedge | RE_HEDGE_50 | M2.5 |
| **Close Rest** | Remaining hedge exit after partial TP | Close-rest execution + offset semantics | M2.5 |
| **Dynamic BE** | Combined BE math and dynamic exit planning | BE calculator + DL-006/DL-007 hooks (**BL-18** may change DL-007 target) | M2.5 |
| **Trade Exit** | Normal completion, terminal cleanup, flat gates | Completion ticks, flat reconcile | M2.5 |
| **Order Preparation** | Exchange-compatible payloads, precision, links | Prepare modules in live session / hedge execution | M2.6 |
| **Order Execution** | Submit, amend, cancel, confirm, unknown handling | `HlmLiveRealExecutor`, confirm modules | M2.6 |
| **Persistence** | Durable REAL session, preview, drawings | JSON stores, atomic write, revision | M2.7 |
| **Preview** | Planned trade, validation, no exchange authority | `hlm_live_store_v1`, prepare/finalize | M2.7, M2.8 |
| **Chart** | Lines, overlays, drag, reload, RESET presentation | `research_charts.js`, workspace overlays | M2.8 |
| **Trading Box** | Operator panel, polling, compose display | `hlm_hedge_manager_v1.js` | M2.8 |
| **Component Logging** | Per-component diagnostic files | `src/hlm/observability` + legacy emits | M2.9 |
| **Central Main Trade Timeline** | Cross-component E2E audit | `hlm_execution_trace_v1` JSONL (**sole writer**) | M2.9 |

---

## 5. Data ownership matrix

| Data domain | Semantic authority | Planned vs confirmed distinction | Existing implementation |
|-------------|-------------------|----------------------------------|-------------------------|
| Exchange positions (REST) | **Exchange Data Authority** / position reads | **Confirmed** when REST reconcile succeeds per PA rules | PA store, REST chain traces |
| Exchange positions (WS) | **Provisional evidence** until reconciled | WS ≠ final authority alone | WS parsers + worker merge |
| Open / conditional orders | **Exchange Data Authority** + confirm modules | REST ACK ≠ confirmed open | Open order lists, `order_create_confirmed` |
| `order_map` binding | **Session persistence** records bind intent | **Binding ≠ confirmed open order** (M2.6/M2.9) | `bind_chart_line_to_exchange` |
| Planned preview qty/prices | **Preview** | Planned only | Preview `action_lines`, strategy |
| Pending order qty | **Order preparation + session** | Pending until terminal confirm | Pending intent, omap |
| Partial fills | **Accounting + confirm** | Partial execution quantities | WS cum qty, ledger |
| Accounting qty / economics | **Accounting** | Ledger-derived | `accounting_apply`, BE inputs |
| `hlm_main_state` / lifecycle | **State Machine** | Derived from authoritative inputs | Dual-write with legacy hint (known mismatch risk tg11) |
| Write authorization | **Trading Manager** | Allows/denies mutations | Coordinator gates |
| Strategy calculations | **Respective strategy component** | Outputs are proposals until authorized | Calculators in M2.5 |
| Final exchange payloads | **Order Preparation** | Prepared parameters | Prepare/* modules |
| Durable REAL state | **Persistence** | Revision + generation enforced | `real_exec.json`, locks |

**Approved rule (A03):** Do not change REST/WS evidence selection or quantity precedence without a **separately approved, evidence-based** implementation plan.

---

## 6. Existing interface preservation requirements

Implementation must preserve productive contracts documented in M2 unless a **separate operator decision** explicitly covers Chart/Trading Box (A09) or another protected surface.

| Area | Preserve (non-exhaustive) | M2 |
|------|---------------------------|-----|
| Chart APIs | `GET /api/research/overlays`, `POST .../drawings/event`, preview drag, overlay fingerprints | M2.8 |
| REAL APIs | `live/start`, `live/real/state` (`light` / `full`), `state_mode`, worker_tick flag | M2.8, M2.9 |
| Identities | `live_setup_id`, `trade_generation`, `live_line_ref`, `hlm-exit:{setup}:{kind}` overlay ids | M2.8 |
| Preview | `preview.revision` stale semantics | M2.7 |
| Drag | `commandRef` ownership (C02); uncertain amend `keep_pending` | M2.8 |
| Overlay refresh | `sessionLive \|\| fpChanged` (C03); 140 ms debounce; poll schedule (5 s light, ~40 s UI full, 20 s worker full) | M2.8, M2.9 |
| C01 partial TP | `append_real_partial_tp_overlay`, SIM strip, canonical id dedupe | M2.8 |
| Execution | Confirm state machines; unknown outcome reconcile; ownership + link gen | M2.6 |
| Persistence | Atomic writes, `serialized_setup`, session revision | M2.7 |
| Trace | `HLM_EXECUTION_TRACE_MODE`; single JSONL writer; redaction keys | M2.9 |

---

## 7. Trading business logic

Normative detail: **[PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md](PHASE_M3_1_APPROVED_NORMAL_TRADING_BUSINESS_LOGIC_20261218.md)** (BL-01–BL-23).

### Approved quantity semantics (primary = 500 units, complete fills)

| Phase | Approved target quantity |
|-------|--------------------------|
| Initial hedge target | **250** (50% of 500 primary) |
| Initial Partial TP (after full initial hedge fill) | **125** (50% of 250 executed hedge) |
| Remaining hedge after full Partial TP | **125** |
| Re-Hedge restoration target | **250** total hedge exposure |
| Close Rest | **Remaining confirmed hedge qty** (e.g. 125 before Re-Hedge) |

### Scenario A — Close Rest fills first

If Close Rest fills completely and **confirmed hedge exposure becomes zero**, adjust any active Re-Hedge quantity toward the **full hedge target (250)** subject to existing pending-order, ownership, and authorization contracts. **No duplicate opening quantities** (BL-09).

### Scenario B — Re-Hedge fills first

If Re-Hedge fills and restores hedge target, **cancel** the superseded Close Rest order and **confirm terminal status** per existing cancel/confirm contracts (BL-10).

### Additional approved rules (summary)

- **Direction:** LONG-primary and SHORT-primary share one system (BL-01); mapping table in M3.1 doc.
- **Dynamic BE / exits:** Ledger-based BE; independent dynamic exit legs (BL-12–BL-15); chart lines show **confirmed** prices.
- **BL-18 (approved change):** Independent final leg exits — **do not** auto market-close the other leg on first final fill; reconcile with existing **DL-007** productive behavior via **future approved** implementation only.
- **BL-19:** Final exit phase is a **business concept** — no new persisted SM fields decided here.
- **Deferred:** Partial fills, unknown outcomes, edge races (BL-22); performance verification gate (BL-23).

**Existing vs target:** Partial TP execution basis (executed hedge vs preview F2 illustration) and BL-18 vs DL-007 remain **implementation reconciliation** items, not settled by this architecture doc alone.

---

## 8. Component logging requirements (A10)

| Requirement | Approved target | Existing infrastructure |
|-------------|-----------------|-------------------------|
| Per-component logs | Each important component has **independently useful** log output | `HLM_OBSERVABILITY_LOG_ROOT` component files (M2.9 §B) |
| Central timeline | **Execution Trace** JSONL is the cross-component trade timeline | `hlm_execution_trace_v1` — **no competing writer** |
| Diagnostic fields | Where applicable: inputs, calc in/out, action, authorization, block reason, prepared params, ACK, confirm, resulting state, persist outcome, timing, errors; else **N/A** | Partial today per M2.9 matrix |
| Correlation | Reuse existing ids (`symbol`, `live_setup_id`, `trade_generation`, `live_line_ref`, `order_id`, `action_id`, …) | No new correlation IDs in M3.1 |
| Safety | Fail-soft emit, redaction, async queues, rotation | Documented M2.9 §H |
| Timing persistence | **Requirement:** persist relevant timing (e.g. `HedgeExecutionTiming`, `live_start_timing`) into durable audit — **implementation separately approved** (BL-23, M2.9 open item) | Marks returned in API; **not** archived in tg11 slice |

---

## 9. Component verification requirements (A11)

Each important component’s **completion criteria** include logging sufficiency (§8) and:

| Level | Purpose |
|-------|---------|
| 1. Unit tests | Pure logic, calculators, formatters |
| 2. Component tests | Single component with mocked ports |
| 3. Interface tests | API/contract between components |
| 4. Offline trade replay | JSONL/trace/fixture replay |
| 5. Functional regression | Legacy + `tests/hlm_v2` gates |
| 6. Operator personal REAL verification | Explicit scope doc; no blanket “stable” from unit tests alone |

**M3.1:** Do not create or execute tests. Reuse `tests/hlm_v2/*`, production-tree trace tests cited in M2.9.

---

## 10. Protected components

| Component | Protection level | Change policy |
|-----------|------------------|---------------|
| **Chart** (`research_charts.js`, workspace overlay compose) | Functional baseline + Golden reference | Separate operator decision per A09 |
| **Trading Box** (`hlm_hedge_manager_v1.js`) | Same | Separate operator decision |
| **C01–C03** corrections | Personally partially verified REAL | Preserve contracts in §6 |
| **Execution safety** | Arming, gen sync, ownership, RESET | Never weaken without approved plan |
| **Production runtime tree** | Not development worktree | Byte-deploy only with preflight + approval |

---

## 11. Implementation safety requirements (A13, A14)

### Per-assignment gates (A13)

1. Record immutable baseline SHA (production bytes and/or canonical Git).  
2. Explicit file and function scope.  
3. Intended behavior vs **unchanged** behavior.  
4. Minimal implementation plan → **`IMPLEMENTATION_PLAN_AWAITING_APPROVAL`** → operator approval.  
5. Independent verification evidence.  
6. One functional commit scope; recovery tag; push; `git ls-remote` verify.  
7. **Stop** if scope expansion required.  
8. Production deploy/restart/REAL arm — **separate** approval.

### Technical protection before M6 (A14)

Must be **independently verified** as enforceable (not policy text alone):

- Production source write protection  
- Approved file scope enforcement  
- Git operation restrictions  
- Test exchange isolation  
- No unauthorized service/runtime changes  
- No hook/preflight bypass without explicit authorization  

**M3.1 does not implement** these mechanisms.

### Development preflight (existing)

Before HLM source edits: `python3 hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py dev --root "$(pwd)"` — non-zero → STOP.

---

## 12. Unresolved technical questions (later approval)

| ID | Topic | Notes |
|----|--------|--------|
| U-01 | **BL-18 vs DL-007** | Productive remainder-close vs approved independent final exits |
| U-02 | **DL-006** review | Must not override BL-18 without operator approval (BL-22) |
| U-03 | **Partial TP basis alignment** | P1HFG vs preview F2 inputs (M2 index #2) |
| U-04 | **Coordinator vs SM qty sources** | `current_*` vs `observed_rest_*` (M2 index #1) |
| U-05 | **~2926 ms** hedge-open interior | No preserved trace subdivision; timing persist requirement (A10) |
| U-06 | **Trace mode STANDARD vs FULL** | Volume, retention, queue-drop risk (M2.9 L) |
| U-07 | **Dual hedge drag paths** | Preview CR vs REAL native amend when bound (M2.8) |
| U-08 | **V2 chart integration flag** | Single preview mutation authority when flag on/off |
| U-09 | **Modular cutover phases** | Which bodies move from dashboard to `src/hlm` per assignment |
| U-10 | **BL-19 persistence** | Final exit phase without new SM fields — how represented in session |
| U-11 | **SHORT-primary REAL parity** | Target symmetry vs personally verified LONG-primary paths |
| U-12 | **M6 technical protection design** | Enforceable vs documented-only |

---

## 13. Completion and acceptance criteria

**This document is accepted for M3 planning when:**

1. Operator confirms A01–A14 and §4–§5 match intent.  
2. M3.1 business logic doc (BL-01–BL-23) is referenced as normative for trading semantics.  
3. M2 interface specs remain the authoritative **existing contract** inventory until superseded by approved implementation checkpoints.  
4. No claim is made that target = current production behavior everywhere (hybrid + gaps explicit).  

**M3 phase completion (future, not M3.1):** Each implementation milestone closes specific U-xx items with evidence, passes relevant verification levels (§9), and updates recovery checkpoints without rewriting frozen baselines.

**Explicit non-goals of M3.1:** No source changes; no test execution; no production deploy; no new logging; no legacy bulk removal; no Chart/Trading Box redesign.

---

## Document lineage

| Class | Meaning |
|-------|---------|
| **Existing productive implementation** | Behavior at `b6240277` and M2 read-only analysis |
| **Approved target responsibility** | A01–A14, §4–§8, M3.1 BL-* |
| **Unverified technical assumption** | Performance tails, incomplete REAL branches (C02 uncertain), Close Rest on tg11 |
| **Future implementation decision** | U-01–U-12, timing persist, modular cutover, DL reconciliations |