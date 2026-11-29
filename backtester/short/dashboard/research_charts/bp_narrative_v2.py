"""Narrative v3 from canonical BP-FIX v2 outputs."""

from __future__ import annotations

from research_charts.bp_audit_v1 import filter_events


def paragraph_from_context(ctx: dict) -> str:
    asof = ctx["asof_utc"]
    price = ctx["price"]
    reg = ctx.get("regime", "?")
    lo = ctx["canonical_gaps"]["lower"]
    up = ctx["canonical_gaps"]["upper"]
    lmax = lo.get("LANDSCAPE_MAX_GAP") or {}
    lloc = lo.get("LARGEST_LOCAL_GAP_VS_PRICE") or {}
    umax = up.get("LANDSCAPE_MAX_GAP") or {}
    ul = ctx["lower_landscape"]
    uu = ctx["upper_landscape"]
    parts = [
        f"Stand {asof} (Modus A). Preis {price:.6f}, Regime {reg}.",
        f"Lower: {ul['pool_count']} ACTIVE-IDs, {ul['logical_origins']} logische Ursprünge, "
        f"Union {ul['union']:.6f}.",
        f"Globale größte Lower-Gap (LANDSCAPE_MAX_GAP): Breite {lmax.get('gap_width', 0):.6f} "
        f"[{lmax.get('gap_bottom', 0):.6f}–{lmax.get('gap_top', 0):.6f}].",
    ]
    if lloc:
        parts.append(
            f"Lokal größte Gap unterhalb des Preises: {lloc.get('gap_width', 0):.6f} "
            f"(Definition LARGEST_LOCAL_GAP_VS_PRICE)."
        )
    parts.append(
        f"Upper: {uu['pool_count']} IDs, {uu['logical_origins']} Ursprünge; "
        f"LANDSCAPE_MAX_GAP {umax.get('gap_width', 0):.6f}."
    )
    parts.append("Kein REVERSAL_CONFIRMATION / kein Boden aus Landscape allein.")
    return " ".join(parts)


def build_story_v3(contexts: list[dict], filtered_events: list[dict]) -> str:
    by_day: dict[str, list] = {}
    for e in filtered_events:
        by_day.setdefault(e["asof_utc"][:10], []).append(e)
    lines = [
        "# Big Picture Marktgeschichte v3 (BP-FIX kanonisch)",
        "",
        "Gaps: **LANDSCAPE_MAX_GAP** = volle Landschaft; **LARGEST_LOCAL_GAP_VS_PRICE** = größte Gap auf der Preisseite.",
        "Ursprünge: **origin_logical_v2** (Micro+Normal gleicher Timestamp = ein Ursprung).",
        "",
    ]
    c0 = contexts[0]
    lines.append(paragraph_from_context(c0))
    lines.append("")
    for day in sorted(by_day):
        evs = [e for e in by_day[day] if e["type"] not in ("ZONE_TOUCH",)]
        if not evs:
            continue
        lines.append(f"## {day}")
        for e in evs[:25]:
            lines.append(f"- {e['asof_utc']} {e['type']} { {k:v for k,v in e.items() if k not in ('asof_utc','type')} }")
        lines.append("")
    lines.append(f"Gefilterte Struktur-Events: {len(filtered_events)}")
    return "\n".join(lines) + "\n"
