# HLM-A1C — Master Specification Integrity (FINAL)

**Date (UTC):** 2026-11-30  
**Endstatus:** `HLM_A1C_SPEC_INTEGRITY_VERIFIED`

## Prüfsummen

| Datei | Bytes | SHA-256 |
|-------|-------|---------|
| `hedge_line_manager_v1/docs/MASTER_PLAN.md` | **15732** | `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` |

Encoding: UTF-8. Strukturierte Markdown-Version (Rev. 1.1, §-Überschriften).

## Eindeutige Spezifikation

- Keine zweite aktive Master-Datei im Repo (Grep: nur `hedge_line_manager_v1/docs/MASTER_PLAN.md` als Vertrag).
- Satellite-Docs verweisen auf MASTER_PLAN (BYBIT_API_SPEC, ACCEPTANCE_TESTS) — kein inhaltlicher Widerspruch.

## AGENTS.md / Cursor Rule

- `AGENTS.md`: vier Pflichtdocs vor HLM-Arbeit.
- `.cursor/rules/hedge-line-manager-v1.mdc`: erweitert um `manual_long_box_orders_v1.py` (A1C, siehe Diff nur Rule).
- `alwaysApply: false` — Regel greift bei passenden `globs`, nicht global.

## A1B-Nachzug

A1B-Mismatch (15620 B) behoben durch Nutzerkorrektur der `MASTER_PLAN.md`; KI-006 geschlossen.

**STOP-Kriterium Hash:** nicht ausgelöst — Weiterleitung A2 erlaubt innerhalb AUTO-V1.