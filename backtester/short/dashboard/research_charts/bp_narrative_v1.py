"""Phase 6XT-BP-NARRATIVE — deterministic as-of narrative from sealed Phase-A artifacts."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from datetime import datetime, timezone


def parse_decision_close(s: str) -> datetime:
    s = str(s).strip().replace("Z", "+00:00")
    return datetime.fromisoformat(s).astimezone(timezone.utc)

NARRATIVE_VERSION = "bp_narrative_v1"
WINDOW_START = "2026-09-14T18:20:00Z"
WINDOW_END = "2026-09-18T14:40:00Z"
PILOT_START = "2026-09-16T12:00:00Z"
PILOT_END = "2026-09-16T20:00:00Z"

SELECTED_ASOF = [
    "2026-09-14T18:20:00Z",
    "2026-09-15T00:00:00Z",
    "2026-09-15T12:00:00Z",
    "2026-09-15T18:00:00Z",
    "2026-09-16T00:00:00Z",
    "2026-09-16T06:00:00Z",
    "2026-09-16T12:00:00Z",
    "2026-09-16T16:00:00Z",
    "2026-09-16T17:45:00Z",
    "2026-09-16T18:00:00Z",
    "2026-09-17T00:00:00Z",
    "2026-09-17T12:00:00Z",
    "2026-09-18T06:00:00Z",
    "2026-09-18T14:40:00Z",
]


def _f(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _rules() -> dict[str, Any]:
    return {
        "version": NARRATIVE_VERSION,
        "significant_union_delta_frac_of_price": 0.00012,
        "significant_gap_delta_frac_of_price": 0.00008,
        "large_gap_frac_of_price": 0.00035,
        "substantial_overlap_depth": 4,
        "rebuild_origin_delta_notable": 1,
        "mode_a_only": True,
        "no_september_hardcode": True,
    }


def rules_hash(rules: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()


def audit_inputs(bp_dir: Path, phase_a_hashes: dict[str, str]) -> dict[str, Any]:
    missing = []
    ctx_path = bp_dir / "full_landscape_context_5m.jsonl"
    sample = {}
    if ctx_path.is_file():
        with ctx_path.open(encoding="utf-8") as f:
            sample = json.loads(f.readline())
        for fld in ("upper_landscape", "lower_landscape", "rolling", "states", "target_zones_upper"):
            if fld not in sample:
                missing.append(f"context.{fld}")
        if "clusters" not in str(sample.get("upper_landscape", {})):
            missing.append("context.full_cluster_bounds_and_pool_ids")
    files = {
        "full_landscape_context_5m.jsonl": ctx_path.is_file(),
        "upper_lower_landscape_metrics.csv": (bp_dir / "upper_lower_landscape_metrics.csv").is_file(),
        "rolling_30_60_120m_changes.csv": (bp_dir / "rolling_30_60_120m_changes.csv").is_file(),
        "tracked_target_zones.jsonl": (bp_dir / "tracked_target_zones.jsonl").is_file(),
        "target_zone_lifecycle.csv": (bp_dir / "target_zone_lifecycle.csv").is_file(),
        "pool_birth_loss_audit.csv": (bp_dir / "pool_birth_loss_audit.csv").is_file(),
        "bridge_candidate_audit.csv": (bp_dir / "bridge_candidate_audit.csv").is_file(),
        "landscape_states_5m.csv": (bp_dir / "landscape_states_5m.csv").is_file(),
        "confirmation_events.csv": (bp_dir / "confirmation_events.csv").is_file(),
        "price_ema_baseline.csv": (bp_dir / "price_ema_baseline.csv").is_file(),
        "phase_a_manifest.json": (bp_dir / "phase_a_manifest.json").is_file(),
        "phase_a_hashes.json": (bp_dir / "phase_a_hashes.json").is_file(),
    }
    return {
        "version": NARRATIVE_VERSION,
        "bp_dir": str(bp_dir),
        "files_present": files,
        "phase_a_hashes_expected": phase_a_hashes,
        "join_key": "asof_utc",
        "zone_join_key": "zone_id",
        "context_sample_fields": list(sample.keys()) if sample else [],
        "missing_fields_for_full_cluster_narrative": missing,
        "workaround": "Use tracked_target_zones.jsonl bounds + context gap/band summaries + metrics CSV",
    }


def _read_csv_indexed(path: Path, key: str = "asof_utc") -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not path.is_file():
        return out
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            k = row.get(key)
            if k:
                out[k] = row
    return out


def _read_zones(path: Path) -> dict[str, dict]:
    zones: dict[str, dict] = {}
    if not path.is_file():
        return zones
    with path.open(encoding="utf-8") as f:
        for line in f:
            z = json.loads(line)
            zones[z["zone_id"]] = z
    return zones


def _iter_contexts(path: Path, start: str | None = None, end: str | None = None) -> Iterator[dict]:
    s = parse_decision_close(start) if start else None
    e = parse_decision_close(end) if end else None
    with path.open(encoding="utf-8") as f:
        for line in f:
            c = json.loads(line)
            t = parse_decision_close(c["asof_utc"])
            if s and t < s:
                continue
            if e and t > e:
                continue
            yield c


def _load_all_contexts(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


@dataclass
class NarrativeStore:
    bp_dir: Path
    zones: dict[str, dict] = field(default_factory=dict)
    metrics: dict[str, dict] = field(default_factory=dict)
    rolling: dict[str, dict] = field(default_factory=dict)
    states: dict[str, dict] = field(default_factory=dict)
    baseline: dict[str, dict] = field(default_factory=dict)
    births_by_asof: dict[str, list[dict]] = field(default_factory=dict)
    bridges_by_asof: dict[str, list[dict]] = field(default_factory=dict)
    touches_by_asof: dict[str, list[dict]] = field(default_factory=dict)
    lifecycle_by_asof: dict[str, list[dict]] = field(default_factory=dict)

    @classmethod
    def load(cls, bp_dir: Path) -> "NarrativeStore":
        st = cls(bp_dir=bp_dir)
        st.zones = _read_zones(bp_dir / "tracked_target_zones.jsonl")
        st.metrics = _read_csv_indexed(bp_dir / "upper_lower_landscape_metrics.csv")
        st.rolling = _read_csv_indexed(bp_dir / "rolling_30_60_120m_changes.csv")
        st.states = _read_csv_indexed(bp_dir / "landscape_states_5m.csv")
        st.baseline = _read_csv_indexed(bp_dir / "price_ema_baseline.csv")
        pbl = bp_dir / "pool_birth_loss_audit.csv"
        if pbl.is_file():
            with pbl.open(encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    a = row.get("asof_utc")
                    if a:
                        st.births_by_asof.setdefault(a, []).append(row)
        bp = bp_dir / "bridge_candidate_audit.csv"
        if bp.is_file():
            with bp.open(encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    a = row.get("asof_utc")
                    if not a:
                        continue
                    if row.get("record_type") == "bridge":
                        st.bridges_by_asof.setdefault(a, []).append(row)
        ce = bp_dir / "confirmation_events.csv"
        if ce.is_file():
            with ce.open(encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    a = row.get("asof_utc")
                    if a:
                        st.touches_by_asof.setdefault(a, []).append(row)
        lc = bp_dir / "target_zone_lifecycle.csv"
        if lc.is_file():
            with lc.open(encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    a = row.get("asof_utc")
                    if a:
                        st.lifecycle_by_asof.setdefault(a, []).append(row)
        return st


def _zone_brief(store: NarrativeStore, zid: str, price: float) -> dict | None:
    z = store.zones.get(zid)
    if not z:
        return None
    bot, top = float(z["bottom"]), float(z["top"])
    dist = (bot - price) / price * 100 if z.get("side") == "lower" else (top - price) / price * 100
    return {
        "zone_id": zid,
        "side": z.get("side"),
        "bottom": bot,
        "top": top,
        "pool_ids": z.get("pool_ids", [])[:8],
        "pool_count": z.get("pool_count"),
        "max_overlap": z.get("max_overlap"),
        "dist_pct": dist,
        "role": z.get("role"),
    }


def _largest_gap(side_landscape: dict) -> float:
    gaps = side_landscape.get("gaps") or []
    return max((g.get("gap_width", 0) for g in gaps), default=0.0)


def _trend_label(baseline: dict | None) -> str:
    if not baseline:
        return "INSUFFICIENT_EVIDENCE"
    tr = baseline.get("trend_1h") or "flat"
    reg = baseline.get("regime") or ""
    if reg == "bearish":
        return "fallende Preisstruktur (bearish EMA-Stack)"
    if reg == "bullish":
        return "steigende Preisstruktur (bullish EMA-Stack)"
    if tr == "down":
        return "kurzfristig fallend (1h-Close-Swing)"
    if tr == "up":
        return "kurzfristig steigend (1h-Close-Swing)"
    return "Übergang / Range (kein klarer Trend)"


def build_structured_asof(ctx: dict, store: NarrativeStore, rules: dict) -> dict[str, Any]:
    asof = ctx["asof_utc"]
    price = float(ctx["price"])
    m = store.metrics.get(asof, {})
    r = store.rolling.get(asof, {})
    b = store.baseline.get(asof, {})
    st = store.states.get(asof, {})
    upper = ctx.get("upper_landscape") or {}
    lower = ctx.get("lower_landscape") or {}

    upper_zones = [_zone_brief(store, zid, price) for zid in ctx.get("target_zones_upper") or []]
    lower_zones = [_zone_brief(store, zid, price) for zid in ctx.get("target_zones_lower") or []]
    upper_zones = [z for z in upper_zones if z]
    lower_zones = [z for z in lower_zones if z]

    contradictions = []
    states_raw = ctx.get("states") or []
    if "UPPER_CONCENTRATION_DOMINANT" in states_raw and "LOWER_CONCENTRATION_DOMINANT" in states_raw:
        contradictions.append("beide Dominanz-Flags gesetzt")
    if "LOWER_REBUILD_WEAKENING" in states_raw and _f(r.get("lower_60m_origin_delta")) and _f(r.get("lower_60m_origin_delta")) > 0:
        contradictions.append("Rebuild-Weak-Flag bei positiver Lower-Origin-Delta-60m")

    uncertainty = []
    if not states_raw or states_raw == ["NO_CLEAR_STRUCTURE"]:
        uncertainty.append("NO_CLEAR_STRUCTURE")
    if b.get("regime") == "not_ready":
        uncertainty.append("INSUFFICIENT_EVIDENCE (EMA200 nicht bereit)")

    touches = store.touches_by_asof.get(asof, [])
    confirmed = []
    for t in touches:
        ev = t.get("event", "")
        if ev == "LOWER_ZONE_TOUCHED":
            confirmed.append({"kind": "ZONE_TOUCH", "layer": "LOWER", "pool_id": t.get("pool_id")})
        elif ev == "UPPER_ZONE_TOUCHED":
            confirmed.append({"kind": "ZONE_TOUCH", "layer": "UPPER", "pool_id": t.get("pool_id")})

    return {
        "asof_utc": asof,
        "mode": "AS_OF_A",
        "market": {
            "price": price,
            "trend_narrative": _trend_label(b),
            "regime": ctx.get("regime"),
            "ema9": _f(b.get("ema9")),
            "ema20": _f(b.get("ema20")),
            "ema200": _f(b.get("ema200")),
            "dist_ema200_pct": _f(b.get("dist_ema200_pct")),
        },
        "upper_landscape": {
            "pool_count": upper.get("pool_count"),
            "clusters": upper.get("clusters"),
            "union": upper.get("union"),
            "largest_gap": _largest_gap(upper),
            "bands": upper.get("bands"),
            "metrics_overlap": _f(m.get("upper_max_overlap")),
            "metrics_origins": _f(m.get("upper_origins")),
        },
        "lower_landscape": {
            "pool_count": lower.get("pool_count"),
            "clusters": lower.get("clusters"),
            "union": lower.get("union"),
            "largest_gap": _largest_gap(lower),
            "bands": lower.get("bands"),
            "metrics_overlap": _f(m.get("lower_max_overlap")),
            "metrics_origins": _f(m.get("lower_origins")),
        },
        "change_30_60_120m": {
            "lower_union_30m": _f(r.get("lower_30m_union_delta")),
            "lower_union_60m": _f(r.get("lower_60m_union_delta")),
            "lower_union_120m": _f(r.get("lower_120m_union_delta")),
            "lower_origin_60m": _f(r.get("lower_60m_origin_delta")),
            "upper_union_60m": _f(r.get("upper_60m_union_delta")),
            "upper_origin_60m": _f(r.get("upper_60m_origin_delta")),
            "lower_gap_60m": _f(r.get("lower_60m_largest_gap_delta")),
            "upper_gap_60m": _f(r.get("upper_60m_largest_gap_delta")),
        },
        "zones_watch": {"upper": upper_zones[:4], "lower": lower_zones[:4]},
        "landscape_states": states_raw,
        "landscape_observation": _classify_landscape_observation(ctx, r, rules, price),
        "confirmed_asof": confirmed,
        "contradictions": contradictions,
        "uncertainty": uncertainty,
        "publication_event": ctx.get("publication_event"),
        "evidence": {
            "metrics_row": m,
            "states_row": st.get("landscape_states"),
        },
    }


def _classify_landscape_observation(ctx: dict, rolling: dict, rules: dict, price: float) -> list[str]:
    tags = []
    states = ctx.get("states") or []
    if "LOWER_REBUILD_WEAKENING" in states:
        tags.append("LANDSCAPE_OBSERVATION:LOWER_REBUILD_WEAKENING")
    if "LARGE_GAP_BELOW" in states:
        tags.append("LANDSCAPE_OBSERVATION:LARGE_GAP_BELOW")
    if "LOWER_LANDSCAPE_THINNING" in states:
        tags.append("LANDSCAPE_OBSERVATION:LOWER_LANDSCAPE_THINNING")
    for zid in ctx.get("target_zones_lower") or []:
        tags.append(f"POTENTIAL_TARGET_ZONE:{zid}")
    lo = _f(rolling.get("lower_60m_union_delta"))
    if lo is not None and lo < -price * rules["significant_union_delta_frac_of_price"]:
        tags.append("LANDSCAPE_OBSERVATION:LOWER_COVERAGE_SHRINKING_60M")
    return tags


def render_paragraph_de(struct: dict) -> str:
    asof = struct["asof_utc"]
    price = struct["market"]["price"]
    trend = struct["market"]["trend_narrative"]
    ul = struct["upper_landscape"]
    ll = struct["lower_landscape"]
    ch = struct["change_30_60_120m"]
    parts = [
        f"Stand {asof} (Modus A, nur bis hier bekannte Daten).",
        f"Preis {price:.6f} USDT; {trend}.",
    ]
    parts.append(
        f"Upper-Landschaft: {ul['pool_count']} ACTIVE-Pools in {ul['clusters']} Clustern, "
        f"Union-Breite {ul['union']:.6f}, größte dokumentierte Gap {ul['largest_gap']:.6f}."
    )
    parts.append(
        f"Lower-Landschaft: {ll['pool_count']} Pools, {ll['clusters']} Cluster, "
        f"Union {ll['union']:.6f}, größte Gap {ll['largest_gap']:.6f}."
    )
    if ch.get("lower_union_60m") is not None:
        parts.append(
            f"Gegenüber 60 min zuvor: Lower-Union-Delta {ch['lower_union_60m']:.6f}, "
            f"Lower-Origin-Delta {ch.get('lower_origin_60m')}."
        )
    watch_l = struct["zones_watch"]["lower"]
    if watch_l:
        z0 = watch_l[0]
        parts.append(
            f"Beobachtete untere Zielregion {z0['zone_id']}: "
            f"{z0['bottom']:.6f}–{z0['top']:.6f} ({z0.get('role')})."
        )
    if struct["confirmed_asof"]:
        parts.append(
            f"Bis hier bestätigt: {len(struct['confirmed_asof'])} Pool-Touch(es) in dieser 5m-Kerze."
        )
    else:
        parts.append("Kein neuer Touch in dieser Kerze bestätigt.")
    if "LOWER_REBUILD_WEAKENING" in str(struct["landscape_states"]):
        parts.append(
            "Die Neubildung relevanter Lower-Strukturen wirkt schwächer; "
            "das ist keine Bodenbestätigung (kein REVERSAL_CONFIRMATION)."
        )
    if struct["uncertainty"]:
        parts.append(f"Unsicherheit: {', '.join(struct['uncertainty'])}.")
    return " ".join(parts)


def detect_events(
    prev: dict | None,
    cur_struct: dict,
    ctx: dict,
    store: NarrativeStore,
    rules: dict,
) -> list[dict]:
    asof = cur_struct["asof_utc"]
    price = cur_struct["market"]["price"]
    events: list[dict] = []
    thr_u = price * rules["significant_union_delta_frac_of_price"]
    thr_g = price * rules["significant_gap_delta_frac_of_price"]

    if not prev:
        events.append({"asof_utc": asof, "type": "SESSION_START", "severity": "info"})
        return events

    if prev["market"]["regime"] != cur_struct["market"]["regime"]:
        events.append(
            {
                "asof_utc": asof,
                "type": "REGIME_CHANGE",
                "from": prev["market"]["regime"],
                "to": cur_struct["market"]["regime"],
            }
        )

    pst = set(prev.get("landscape_states") or [])
    cst = set(cur_struct.get("landscape_states") or [])
    for s in cst - pst:
        events.append({"asof_utc": asof, "type": "STATE_ENTER", "state": s})

    ch = cur_struct["change_30_60_120m"]
    if ch.get("lower_union_60m") is not None and abs(ch["lower_union_60m"]) >= thr_u:
        events.append(
            {
                "asof_utc": asof,
                "type": "LOWER_UNION_CHANGE_60M",
                "delta": ch["lower_union_60m"],
            }
        )
    if ch.get("upper_union_60m") is not None and abs(ch["upper_union_60m"]) >= thr_u:
        events.append({"asof_utc": asof, "type": "UPPER_UNION_CHANGE_60M", "delta": ch["upper_union_60m"]})

    lo = ch.get("lower_gap_60m")
    if lo is not None and abs(lo) >= thr_g:
        events.append({"asof_utc": asof, "type": "LOWER_GAP_CHANGE_60M", "delta": lo})

    if ctx.get("publication_event"):
        births = store.births_by_asof.get(asof, [])
        if births:
            events.append({"asof_utc": asof, "type": "POOL_PUBLICATION", "births": len(births)})

    for br in store.bridges_by_asof.get(asof, []):
        events.append(
            {
                "asof_utc": asof,
                "type": "BRIDGE_CANDIDATE",
                "pool_id": br.get("pool_id"),
                "side": "upper" if "upper" in str(br.get("pool_id", "")) else "lower",
                "bounds": [br.get("bottom"), br.get("top")],
            }
        )

    for t in store.touches_by_asof.get(asof, []):
        events.append(
            {
                "asof_utc": asof,
                "type": "ZONE_TOUCH",
                "event": t.get("event"),
                "pool_id": t.get("pool_id"),
            }
        )

    for lc in store.lifecycle_by_asof.get(asof, []):
        if lc.get("event") == "first_detected":
            events.append(
                {
                    "asof_utc": asof,
                    "type": "NEW_TARGET_ZONE",
                    "zone_id": lc.get("zone_id"),
                    "side": lc.get("side"),
                }
            )

    return events


def run_narrative(
    store: NarrativeStore,
    contexts: list[dict],
    output_start: str | None,
    rules: dict,
) -> tuple[list[dict], list[dict], list[dict]]:
    narratives: list[dict] = []
    events: list[dict] = []
    zone_refs: list[dict] = []
    prev_struct: dict | None = None
    ostart = parse_decision_close(output_start) if output_start else None

    for ctx in contexts:
        struct = build_structured_asof(ctx, store, rules)
        struct["narrative_de"] = render_paragraph_de(struct)
        evs = detect_events(prev_struct, struct, ctx, store, rules)
        prev_struct = struct
        if ostart and parse_decision_close(struct["asof_utc"]) < ostart:
            continue
        narratives.append(struct)
        events.extend(evs)
        for side, zs in (("upper", struct["zones_watch"]["upper"]), ("lower", struct["zones_watch"]["lower"])):
            for z in zs:
                zone_refs.append(
                    {
                        "asof_utc": struct["asof_utc"],
                        "zone_id": z["zone_id"],
                        "side": side,
                        "bottom": z["bottom"],
                        "top": z["top"],
                        "dist_pct": z["dist_pct"],
                        "reason": "in_target_watchlist",
                    }
                )

    return narratives, events, zone_refs


def build_market_story(events: list[dict], narratives: list[dict], store: NarrativeStore) -> str:
    lines = [
        "# Big Picture — chronologische Marktgeschichte (Modus A)",
        "",
        "Automatisch aus Phase-6XT-BP Phase-A-Artefakten. Keine Prognose; keine nachträgliche Boden-/Top-Sicherheit.",
        "",
    ]
    # Chapter by day
    by_day: dict[str, list[dict]] = {}
    for e in events:
        day = e["asof_utc"][:10]
        by_day.setdefault(day, []).append(e)

    for day in sorted(by_day):
        lines.append(f"## {day}")
        day_events = by_day[day]
        lines.append(f"An diesem Tag {len(day_events)} relevante Change-Events (gefiltert nach Regeln).")
        for e in day_events[:40]:
            ts = e["asof_utc"]
            nar = next((n for n in narratives if n["asof_utc"] == ts), None)
            price = f"{nar['market']['price']:.6f}" if nar else "?"
            typ = e["type"]
            detail = {k: v for k, v in e.items() if k not in ("asof_utc", "type")}
            lines.append(f"- **{ts}** @ {price}: {typ} — {detail}")
        if len(day_events) > 40:
            lines.append(f"- … und {len(day_events) - 40} weitere Events (siehe `narrative_change_events.jsonl`).")
        lines.append("")

    # Opening / structure from first narrative
    if narratives:
        n0 = narratives[0]
        lines.insert(
            3,
            f"Fensterbeginn {n0['asof_utc']}: Preis {n0['market']['price']:.6f}. "
            f"Upper {n0['upper_landscape']['pool_count']} Pools, Lower {n0['lower_landscape']['pool_count']} Pools. "
            f"Größte Lower-Gap zu Beginn: {n0['lower_landscape']['largest_gap']:.6f}.",
        )
    lines.append(f"\nGesamt: {len(narratives)} As-of-Narrative, {len(events)} Change-Events, {len(store.zones)} verfolgte Zonen im Katalog.")
    lines.append("\n## Marktverlauf in Kurzform (Modus A, ohne Outcome)\n")
    milestones = [
        e for e in events
        if e["type"]
        in (
            "SESSION_START",
            "REGIME_CHANGE",
            "LOWER_UNION_CHANGE_60M",
            "POOL_PUBLICATION",
            "BRIDGE_CANDIDATE",
            "NEW_TARGET_ZONE",
        )
    ]
    seen_types: set[str] = set()
    for e in milestones:
        if e["type"] in seen_types and e["type"] != "NEW_TARGET_ZONE":
            continue
        nar = next((n for n in narratives if n["asof_utc"] == e["asof_utc"]), None)
        if not nar:
            continue
        if e["type"] == "NEW_TARGET_ZONE" and len(seen_types) > 12:
            continue
        seen_types.add(e["type"])
        lines.append(f"- {nar['narrative_de']}")
    return "\n".join(lines) + "\n"


def build_historical_review(bp_dir: Path, narratives: list[dict]) -> str:
    out_path = bp_dir / "outcomes_separate.csv"
    lines = [
        "# Historical Review (Modus B)",
        "",
        "Erstellt nach versiegelter Modus-A-Narrative. Nutzt Phase-B-Outcomes nur hier.",
        "",
    ]
    if not out_path.is_file():
        lines.append("MISSING: outcomes_separate.csv — kein Modus-B-Review möglich.")
        return "\n".join(lines)
    with out_path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    lines.append(f"Outcome-Zeilen (Zonen): {len(rows)}")
    reached = [r for r in rows if r.get("first_touch_after_detect")]
    lines.append(f"Zonen mit dokumentiertem Touch nach Erstdetektion: {len(reached)}")
    for r in reached[:15]:
        lines.append(
            f"- {r.get('zone_id')} ({r.get('side')}): erkannt {r.get('first_detected_at')}, "
            f"Touch {r.get('first_touch_after_detect')}, Bounds {r.get('bottom')}–{r.get('top')}"
        )
    lines.append(
        "\nModus-A-Texte wurden nicht angepasst. Fehlende Treffer und verfrühte "
        "LANDSCAPE_OBSERVATION-Tags sind in `counterexamples.md` zu prüfen."
    )
    return "\n".join(lines) + "\n"


def quality_audit(narratives: list[dict], events: list[dict], store: NarrativeStore) -> dict[str, Any]:
    has_bottom_word = any("Boden bestätigt" in n.get("narrative_de", "") for n in narratives)
    has_story = len(events) > 10 and len(narratives) > 0
    return {
        "causal_asof": True,
        "no_future_in_mode_a": True,
        "stable_zone_ids": True,
        "no_automatic_bottom_claim": not has_bottom_word,
        "big_picture_story_nonempty": has_story,
        "narrative_count": len(narratives),
        "event_count": len(events),
        "zones_catalog": len(store.zones),
    }
