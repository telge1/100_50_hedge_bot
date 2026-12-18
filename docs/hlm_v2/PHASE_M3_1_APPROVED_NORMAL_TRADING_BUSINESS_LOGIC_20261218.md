# HLM V2 — Phase M3.1: Operator-approved normal trading business logic

**Milestone:** `HLM_V2_M3_1_NORMAL_TRADING_BUSINESS_LOGIC_OPERATOR_APPROVED`  
**Date:** 2026-12-18  
**Protocols:** Global Master Development Protocol **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **documentation only**.

**Baselines:**

| Role | Reference |
|------|-----------|
| Production recovery bytes | `b624027770272e868d131dd722fd29a9e4d2ddb8` |
| M2 architecture analysis checkpoint | `e41928ac7cfdb16e209d854c34c9c3d642d1fece` — [PHASE_M2_COMPLETE_ARCHITECTURE_ANALYSIS_INDEX_20261218.md](PHASE_M2_COMPLETE_ARCHITECTURE_ANALYSIS_INDEX_20261218.md) |
| Canonical DEV | `feature/hlm-modular-v2-v1` @ `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev` |

**Functional status (explicit):** This document records **operator-approved target business logic** for future architecture and implementation planning. It is **not** functional DEV_VERIFIED, not production acceptance, and **does not authorize implementation** by itself (`Master_Prompt.md` — explicit operator approval required for code changes).

**Normative scope:** Requirements **BL-01** through **BL-23** below are **authoritative for approved future target behavior**. Sections labeled **Existing (M2)** describe productive behavior documented in M2.1–M2.9 read-only analysis. Where they differ, **Approved target (M3.1)** takes precedence for M3 planning until separately overridden by the operator.

**STOP** — await joint architecture review before **M3.2**. No implementation authorized.

---

## References to M2 interface analysis

| M2 | Use in M3.1 |
|----|-------------|
| [M2.1](PHASE_M2_1_WEBSOCKET_REST_INTERFACE_SPECIFICATION_20261218.md) | REST/WS evidence for fills and amends |
| [M2.2](PHASE_M2_2_EXCHANGE_DATA_AUTHORITY_INTERFACE_SPECIFICATION_20261218.md) | Confirmed position and order authority |
| [M2.3](PHASE_M2_3_STATE_MACHINE_INTERFACE_SPECIFICATION_20261218.md) | S0–S10 and lifecycle (final exit phase **not** assigned an SM representation here) |
| [M2.4](PHASE_M2_4_TRADING_MANAGER_DECISION_AUTHORIZATION_SPECIFICATION_20261218.md) | Coordinator gates and actions |
| [M2.5](PHASE_M2_5_TRADING_COMPONENT_INTERFACE_BUSINESS_LOGIC_SPECIFICATION_20261218.md) | Eight components, DL-006/DL-007 **existing** behavior |
| [M2.6](PHASE_M2_6_ORDER_EXECUTION_EXCHANGE_CONFIRMATION_INTERFACE_SPECIFICATION_20261218.md) | Execution and confirmation paths |
| [M2.7](PHASE_M2_7_PERSISTENCE_SESSION_MANAGEMENT_INTERFACE_SPECIFICATION_20261218.md) | Session, preview, RESET persistence |
| [M2.8](PHASE_M2_8_CHART_TRADING_BOX_INTERFACE_SPECIFICATION_20261218.md) | Chart lines, drag, Trading Box |
| [M2.9](PHASE_M2_9_LOGGING_TRACING_OBSERVABILITY_INTERFACE_SPECIFICATION_20261218.md) | Trace and timing obligations (BL-23) |

---

## LONG-primary and SHORT-primary direction mapping

| Concept | LONG-primary (approved) | SHORT-primary (approved) |
|---------|-------------------------|---------------------------|
| **Primary leg** | LONG | SHORT |
| **Hedge leg** | SHORT | LONG |
| **Primary quantity** | Confirmed LONG size | Confirmed SHORT size |
| **Hedge target** | 50% of confirmed primary qty | 50% of confirmed primary qty |
| **Initial primary TP** | Initial **LONG** TP (full primary) | Initial **SHORT** TP (full primary) |
| **Hedge Open** | Open **SHORT** hedge | Open **LONG** hedge |
| **Partial TP** | Reduce **hedge** (SHORT) by 50% of **executed hedge** qty | Reduce **hedge** (LONG) by 50% of **executed hedge** qty |
| **Re-Hedge** | Add **SHORT** toward 50% of primary | Add **LONG** toward 50% of primary |
| **Close Rest** | Close remaining **hedge SHORT** | Close remaining **hedge LONG** |
| **Dynamic primary exit** | Dynamic **LONG** TP | Dynamic **SHORT** TP |
| **Dynamic hedge exit** | Dynamic **SHORT** SL | Dynamic **LONG** SL |
| **Shared infrastructure** | Same calculators, coordinator actions, execution port, accounting ledger, precision rules — **one business system**, direction-aware parameters (BL-01) |

---

## Approved requirements BL-01 through BL-23

### BL-01 — Common direction-independent business logic

**Approved target:** LONG-primary and SHORT-primary share common business components, calculation interfaces, and execution infrastructure. Definitions:

- **Primary leg:** operator-selected LONG or SHORT.
- **Hedge leg:** opposite side.
- **Primary quantity:** confirmed primary position quantity.
- **Hedge target:** 50% of confirmed primary quantity.

Do **not** build two independent trading systems.

**Existing (M2):** Productive path is already largely direction-parameterized (`primary_side`, strategy calculators, coordinator actions), but legacy dashboard bodies and modular bridges coexist (M0–M1C). Partial TP preview math historically used a different input basis than P1HFG execution (M2 index discrepancy #2).

---

### BL-02 — Preview

**Approved target:** Preview may contain: symbol; primary direction; planned primary quantity; entry type; limit entry price; initial TP; Hedge Open; Partial TP; Re-Hedge; Close Rest offset; planned chart lines. Preview runs calculations, precision normalization, and validation. Preview **alone** must not authorize exchange writes. Preserve existing valid safety mechanisms.

**Existing (M2):** `hlm_live_store_v1` preview document, `hlm_live_preview_sync_v1`, prepare/finalize paths; Trading Box reads preview/strategy; gates in `hlm_live_gate_v1` (M2.7, M2.8).

---

### BL-03 — REAL START and primary entry

**Approved target:** REAL START authorizes primary entry through existing execution architecture. Use existing clean-start contract, session initialization, and trade generation handling. REST ACK ≠ confirmed fill. **Normal flow assumes complete confirmed fills**; partial-fill edge cases deferred (BL-22). Do **not** remove existing partial-fill handling or safety mechanisms.

**Existing (M2):** `live_start`, clean-start preflight (`hlm_live_real_clean_start_v1`), pending entry session vs full REAL session; worker gen sync (M2.5, M2.7). tg11 evidence: ~826 ms gate→REST return; WS fill authority follows (M2.9).

---

### BL-04 — Initial Primary TP

**Approved target:** After confirmed primary entry, establish initial TP for the **complete** primary position. Before Hedge Open fills: primary TP may close the trade profitably; any remaining Hedge Open order must be cancelled after confirmed primary closure; complete normal trade cleanup. LONG → Initial LONG TP; SHORT → Initial SHORT TP.

**Existing (M2):** Initial long TP drag/amend path; retirement when `dynamic_exits_armed` (M2.8). SHORT-primary symmetry is **target**; verify productive parity in M3 architecture.

---

### BL-05 — Initial Hedge Open

**Approved target:** Hedge target = **50%** of confirmed primary quantity (e.g. primary 1000 → hedge target 500). Use existing instrument precision and pending-order deduction contracts. LONG-primary opens **SHORT** hedge; SHORT-primary opens **LONG** hedge.

**Existing (M2):** `HEDGE_OPEN_50`, `submit_line_order`, conditional prepare (M2.5, M2.6).

---

### BL-06 — Partial TP

**Approved target:** Partial TP quantity = **50% of confirmed executed hedge quantity** (e.g. hedge 500 → partial TP 250; remaining hedge after full partial fill = 250). Canonical requirement is **executed hedge qty**, not planned primary alone. Preview may show **estimated** qty before execution; confirmed execution quantities remain authoritative.

**Existing (M2) vs target:**

| Aspect | Existing (documented) | Approved target (M3.1) |
|--------|----------------------|-------------------------|
| Worker / P1HFG authority | `first_hedge_partial_tp_qty` from cumulative hedge fill context | Align with **50% × executed hedge** |
| Preview / chart F2 illustration | `partial_close_25_qty` (25% × Q0) — same number for 500/250 example, different inputs | Preview estimate allowed; **execution** uses hedge fill basis |

---

### BL-07 — Re-Hedge

**Approved target:** Re-Hedge restores hedge toward **50% of confirmed primary quantity**. Preserve normal flow allowing Re-Hedge staging after confirmed Partial TP **creation**, using expected remaining hedge quantity. Account for confirmed position qty and pending opening quantities. Example: primary 1000, target 500; after partial TP remaining hedge 250 → required Re-Hedge **250**.

**Existing (M2):** `RE_HEDGE_50`, presubmit serialized drags for re-hedge lines (M2.8).

---

### BL-08 — Close Rest

**Approved target:** Eligible after **confirmed Partial TP fill**. Closes **confirmed remaining hedge quantity**. Trigger price from **confirmed hedge entry reference** and configured directional offset. Preserve existing price and precision contracts unless separately approved.

**Existing (M2):** Signed v2 close-rest offset semantics, defer gates in worker/status (M2.5, M2.8).

---

### BL-09 — Close Rest fills before Re-Hedge

**Approved target:** Example: primary 1000, remaining hedge 250; Close Rest fills completely → hedge qty 0. If Re-Hedge order still active, **reconcile its quantity** toward original hedge target 500. **No duplicate opening quantities**.

**Existing (M2):** Coordinator + order reconciliation paths; exact race contracts deferred to BL-22.

---

### BL-10 — Re-Hedge fills before Close Rest

**Approved target:** Example: primary 1000, remaining 250; Re-Hedge fills 250 → hedge qty 500. **Cancel superseded Close Rest** order. Preserve confirmed cancellation and reconciliation contracts.

**Existing (M2):** Native amend and CR paths; cancel ownership (M2.6).

---

### BL-11 — Repeated hedge cycles

**Approved target:** Permit repeated Partial TP, Re-Hedge, and Close Rest cycles when eligible. Use confirmed execution and position evidence. Retain accounting history for completed cycles. **No duplicate active orders**.

**Existing (M2):** P1HFG lifecycle substates; pending intent dedupe (M2.4, M2.5).

---

### BL-12 — Dynamic Break-Even

**Approved target:** Combined BE includes: primary and hedge quantities; average entry prices; realized PnL; execution fees; funding; expected closing fees per existing contract. Use **canonical accounting ledger** and Break-Even calculator. **Do not** derive mathematical BE from manually dragged chart lines. Retire initial TP ownership when dynamic exit phase is established. Preserve existing transition and safety requirements.

**Existing (M2):** `net_pnl_at_price`, DL-006/DL-007 decision hooks in dynamic exit component (M2.5).

---

### BL-13 — Dynamic exit orders

**Approved target:**

| Primary | Dynamic primary exit | Dynamic hedge exit |
|---------|-------------------|-------------------|
| LONG | Dynamic LONG TP (full remaining primary) | Dynamic SHORT SL (full remaining hedge) |
| SHORT | Dynamic SHORT TP | Dynamic LONG SL |

Each active exit covers **complete applicable remaining** position quantity. Use direction-aware precision and exit offset contracts.

**Existing (M2):** E1/E2 trading-stop prepare, `DYNAMIC_BE_EXIT_SYNC` (M2.5, M2.6).

---

### BL-14 — Dynamic exit chart display

**Approved target:** Both active dynamic exit orders appear as **separate** chart lines; **independently draggable**; dragging one must **not** auto-move the other. Operator drag amends the corresponding exchange order via an **existing approved** execution interface. Display **confirmed** amended exchange price. Preserve rollback on failed amendment. **No chart redesign**.

**Existing (M2):** Exit overlays, `execute_exit_drag`, native amend modules (M2.8).

---

### BL-15 — Manual exit price retention and BE resync

**Approved target:**

- After operator manual amend of a dynamic exit: **preserve** confirmed manual price; do not overwrite on ordinary worker ticks, mere market move, or identical BE recalculation.
- When a **new confirmed fill** changes tradeable combined BE during active hedge phase: **recalculate** dynamic exit prices; **auto-synchronize both** applicable exit orders to new BE-based levels; operator may amend again independently.
- No manual/automatic mode switch. **Final exit phase (BL-19)** takes precedence.

**Existing (M2):** Native amend persistence vs worker BE sync — behavior partially documented; full contract is **target** for M3 architecture.

---

### BL-16 — Chart order lifecycle

**Approved target:** Show active confirmed exchange orders. After confirmed full fill processing, **remove** filled order from active chart projection immediately. Remove cancelled/superseded inactive orders. Applies to: Primary Entry; Initial TP; Hedge Open; Partial TP; Re-Hedge; Close Rest; Dynamic LONG TP; Dynamic SHORT SL; Dynamic SHORT TP; Dynamic LONG SL. Preserve accounting, execution history, and logs — removing chart line ≠ deleting execution evidence.

**Existing (M2):** Overlay appenders, `composed_overlays`, overlay_delivery timing gaps (M2.8, C01–C03 evidence).

---

### BL-17 — Position chart lifecycle

**Approved target:** LONG and SHORT **position** lines visible independently of completed order lines. Quantities from **confirmed position evidence**. Remove position line when that leg confirmed closed.

**Existing (M2):** Position panels from `hlm_status`; position authority (M2.2, M2.8).

---

### BL-18 — Independent final position exits (**approved change**)

**Approved target:** When one dynamic **final** exit fills: **do not** automatically market-close the other leg merely because the first filled. Retain remaining position, its active exit order, and last confirmed exit price; permit continued independent operator amendment.

**Existing (M2) vs target:**

| Topic | Existing (M2.5 / M2.6) | Approved target (M3.1) |
|-------|------------------------|-------------------------|
| Remainder after one leg exits | **DL-007** remainder close (`plan_dl007_remainder_close`, `submit_dl007_remainder_close`) — automatic remainder market close sequencing | **BL-18:** independent final exits; **no auto market-close** of other leg |
| Implementation | Productive executor includes DL-007 path | **Do not modify in this assignment**; M3 must reconcile BL-18 vs DL-007 |

This is an explicit **approved change** relative to previously documented **DL-007** automatic remainder-close behavior.

---

### BL-19 — Final exit phase

**Approved target:** After first confirmed **complete** dynamic final exit:

- End hedge cycle.
- Cancel remaining **hedge-cycle** orders (no new Hedge Open, Partial TP, Re-Hedge, Close Rest).
- Keep remaining **final exit** order active.
- Continue calculating/displaying mathematical BE where valid.
- **Stop automatic BE-based repricing** of the remaining final exit.
- Allow manual amendment of remaining exit.

Remaining position closes via its own final exit order. Final exit phase is a **business concept** — **no new persisted state fields** and **no SM representation** decided in this assignment.

**Existing (M2):** Scenario classifiers and full-trade closure ticks documented; mapping to BL-19 is **future architecture** work.

---

### BL-20 — Normal trade completion

**Approved target:** Trade complete only when LONG and SHORT both **confirmed flat**, active orders resolved, and existing completion/cleanup requirements satisfied. Preserve accounting and execution history.

**Existing (M2):** `setup_completed`, flat reconciles, coordinator terminal actions (M2.3–M2.5).

---

### BL-21 — RESET

**Approved target:** Preserve existing **safe RESET** contract. Retain operator preferences where supported: planned primary quantity; entry type; Close Rest offset. Clear obsolete trade-specific chart lines, live order bindings, and manual dynamic exit values per existing reset ownership. Retain historical accounting and execution evidence. Prepare next trade generation under existing clean-start contract.

**Existing (M2):** `safe_reset_setup`, client `HlmSafeResetClientV1` (M2.7, M2.8).

---

### BL-22 — Deferred scenarios and unresolved decisions

**Approved target:** Normal flow assumes **successful confirmed complete fills**. Defer to later phases:

- Partial fills; unknown exchange outcomes; failed cancellation; persistence failure; restart/recovery; concurrent fill/amend interleaving; funding-only or fee-only BE changes without new fill.

Preserve existing legitimate safety mechanisms.

**Open decision — DL-006:** Explicitly review **DL-006 profitable full-close** behavior during M3 architecture planning. Do **not** silently remove DL-006 or allow it to override **BL-18** independent exit behavior without operator approval.

**Existing (M2):** DL-006 referenced in dynamic BE decisions (mark vs BE, emergency lock) (M2.5). DL-007 automatic remainder (see BL-18).

Manual external closure remains **out of scope**.

---

### BL-23 — Future performance verification requirement

**Approved target (future gate, not executed now):** Before **authorized** runtime tests, mandatory **logging and timing preflight**: verify effective logging configuration and end-to-end correlation; measure independently: WS processing; REST; Position Authority; State Machine; Trading Manager; order preparation; lock waiting; exchange requests; confirmations; persistence; Chart and Trading Box updates.

Preserve unresolved **~2926 ms** Hedge Open interval (gate→`order_plan`, tg11) as investigation item ([M2 index](PHASE_M2_COMPLETE_ARCHITECTURE_ANALYSIS_INDEX_20261218.md), Agent2 latency doc).

**This assignment:** No new data collection, logging changes, or profiling.

---

## Worked quantity examples (approved normal flow)

Assume **complete fills**, primary qty **1000**, instrument precision satisfied.

### LONG-primary

| Step | Primary (LONG) | Hedge (SHORT) | Notes |
|------|----------------|---------------|--------|
| After entry fill | 1000 | 0 | Initial LONG TP on 1000 |
| Hedge Open fill | 1000 | **500** | Target 50% |
| Partial TP fill | 1000 | **250** | 50% of 500 hedge |
| Re-Hedge fill (if CR before RH) | 1000 | **500** | +250 toward target |
| Or Close Rest fill (if before RH) | 1000 | **0** | Then reconcile pending RH toward 500 (BL-09) |

### SHORT-primary (symmetric)

| Step | Primary (SHORT) | Hedge (LONG) | Notes |
|------|-----------------|--------------|--------|
| After entry fill | 1000 | 0 | Initial SHORT TP on 1000 |
| Hedge Open fill | 1000 | **500** | |
| Partial TP fill | 1000 | **250** | |

---

## Normal lifecycle diagram (approved target)

```mermaid
stateDiagram-v2
  direction LR
  [*] --> Preview: Prepare validate
  Preview --> RealStart: Operator REAL START
  RealStart --> PrimaryOpen: Confirmed primary fill
  PrimaryOpen --> InitialTP: Initial primary TP live
  PrimaryOpen --> HedgePending: Hedge Open submitted
  HedgePending --> HedgeActive: Confirmed hedge fill
  HedgeActive --> HedgeCycle: Partial TP Re-Hedge Close Rest cycles
  HedgeCycle --> DynamicExits: BE phase armed
  DynamicExits --> FinalExitPhase: First complete dynamic final exit
  FinalExitPhase --> Flat: Remaining final exit fills
  Flat --> [*]: BL-20 complete
  InitialTP --> Flat: Profitable primary-only close BL-04
  Preview --> Preview: RESET BL-21
```

Hedge-cycle internals (BL-09, BL-10, BL-11):

```mermaid
flowchart TD
  A[Partial TP confirmed fill] --> B{Next eligible action}
  B --> C[Close Rest on remaining hedge]
  B --> D[Re-Hedge toward 50% primary]
  C --> E{Close Rest complete before Re-Hedge fill?}
  E -->|Yes BL-09| F[Reconcile Re-Hedge qty to target 500]
  E -->|No| G[Continue cycle]
  D --> H{Re-Hedge complete before Close Rest?}
  H -->|Yes BL-10| I[Cancel superseded Close Rest]
  H -->|No| G
  G --> B
```

---

## Existing behavior versus approved target (summary table)

| ID | Topic | Existing (M2 productive / documented) | Approved target (M3.1) | Implementation |
|----|--------|--------------------------------------|-------------------------|----------------|
| BL-06 | Partial TP qty basis | P1HFG vs preview F2 input divergence possible | 50% × **executed hedge** authoritative | Not in M3.1 |
| BL-18 | One leg final exit | DL-007 remainder market close | Independent final exits; no auto other-leg close | **Approved change** |
| BL-19 | Post-first-final-exit | Partially covered by closure classifiers | Hedge-cycle stop; stop auto BE repricing on survivor | Architecture TBD |
| BL-15 | Manual vs auto BE sync | Partial in amend/overlay docs | Fill-triggered resync; manual preserved until fill | Architecture TBD |
| BL-22 | DL-006 | Profitable full-close decision path exists | Must not override BL-18 without operator approval | **Open** |
| — | Position qty sources | Coordinator vs SM divergence (M2) | Single business contract in M3 planning | Open |
| — | ~2926 ms hedge submit | Unmeasured internal gap (M2.9) | BL-23 future preflight | Investigation only |

---

## Deferred cases (explicit)

Listed in BL-22 plus: manual external closure; partial-fill-normal-flow; persistence/recovery edge specifications; State Machine encoding of final exit phase; SHORT-primary productive parity gaps not proven in M2 REAL traces.

---

## Safety preservation (non-weakening)

M3.1 does not authorize removal of: REAL arming gates; clean-start flat checks; `trade_generation` sync; coordinator write authorization; pending intent serialization; order ownership / `order_link_id`; session revision checks; execution trace redaction; existing partial-fill handlers (even when normal-flow docs assume full fills).

---

## M3 prerequisites following this document

1. Joint architecture review of BL-01–BL-23 and this document (**M3.2+**).
2. Resolution plan for **BL-18 vs DL-007** and **DL-006 vs BL-18** without silent override.
3. Alignment design for **BL-06** preview estimate vs execution authority.
4. BL-23 logging/timing preflight checklist before authorized REAL tests.
5. Separate CONTROLLED implementation plans per `Master_Prompt.md` — **not** authorized by this file alone.

---

**Milestone marker:** `HLM_V2_M3_1_NORMAL_TRADING_BUSINESS_LOGIC_OPERATOR_APPROVED`

**STOP** — do not start M3.2 until joint architecture review.