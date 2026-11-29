"""Phase 6XT-BP-AUDIT V1 — gap/origin/EMA forensic + narrative v2 (read-only)."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

NARRATIVE_VERSION = "bp_audit_v1"
WINDOW_START = "2026-09-14T18:20:00Z"
WINDOW_END = "2026-09-18T14:40:00Z"

AUDIT_CUTS = [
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


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)


def _sha_file(p: Path) -> str | None:
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def origin_key_bp_v1(pool_id: str) -> str:
    """As implemented in dynamic_big_picture_v1 (pool_origin_key)."""
    parts = pool_id.split(":")
    return ":".join(parts[:5]) if len(parts) >= 5 else pool_id


def origin_key_logical_v2(pool_id: str) -> str:
    """Micro+normal with same side+timestamp share one logical origin."""
    parts = pool_id.split(":")
    if len(parts) >= 7:
        return f"{parts[0]}:{parts[1]}:{parts[2]}:{parts[5]}:{parts[6]}"
    return pool_id


def cluster_gaps_from_intervals(intervals: list[tuple[float, float]]) -> list[dict]:
    if len(intervals) < 2:
        return []
    ordered = sorted(intervals, key=lambda x: x[0])
    gaps = []
    for i in range(len(ordered) - 1):
        lo, hi = ordered[i][1], ordered[i + 1][0]
        if hi > lo:
            gaps.append({"gap_bottom": lo, "gap_top": hi, "gap_width": hi - lo})
    return gaps


def merge_clusters_simple(pools: list[dict]) -> list[dict]:
    """Interval merge without external imports."""
    if not pools:
        return []
    intervals = sorted((float(p["bottom"]), float(p["top"])) for p in pools)
    merged: list[tuple[float, float]] = []
    for lo, hi in intervals:
        if not merged or lo > merged[-1][1]:
            merged.append((lo, hi))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
    return [{"bottom": a, "top": b, "width": b - a} for a, b in merged]


def gap_definitions() -> dict[str, Any]:
    return {
        "GAP_LANDSCAPE_MAX": {
            "definition": "Maximum gap_width between adjacent merged clusters over full ACTIVE side (cluster_gaps).",
            "source_field": "upper_lower_landscape_metrics.csv lower_largest_gap / upper_largest_gap",
            "engine": "dynamic_big_picture_v1.landscape_side_metrics -> analyze_side -> cluster_gaps",
        },
        "GAP_CONTEXT_TRUNCATED_MAX": {
            "definition": "Max gap among first 5 gaps stored in full_landscape_context_5m.jsonl (not landscape-wide max).",
            "source_field": "upper_landscape.gaps[:5] / lower_landscape.gaps[:5]",
            "engine": "dynamic_big_picture_v1.run_big_picture ctx builder",
            "known_issue": "Can be much smaller than GAP_LANDSCAPE_MAX when largest gap is outside first five cluster-pair gaps in sort order.",
        },
        "GAP_NARRATIVE_FIELD": {
            "definition": "bp_narrative_v1._largest_gap() on context JSON only — equals GAP_CONTEXT_TRUNCATED_MAX.",
            "source_field": "asof_narratives lower_landscape.largest_gap",
        },
        "GAP_NEAREST_TO_PRICE": {
            "definition": "Not separately stored; first gaps in sorted cluster list often lie far from price on lower side during downtrend.",
        },
    }


def source_contract_audit(bp_dir: Path, nar_dir: Path) -> dict[str, Any]:
    files = {}
    for d, names in (
        (bp_dir, [
            "full_landscape_context_5m.jsonl",
            "upper_lower_landscape_metrics.csv",
            "rolling_30_60_120m_changes.csv",
            "tracked_target_zones.jsonl",
            "target_zone_lifecycle.csv",
            "landscape_states_5m.csv",
            "pool_birth_loss_audit.csv",
            "bridge_candidate_audit.csv",
            "phase_a_manifest.json",
            "phase_a_hashes.json",
            "price_ema_baseline.csv",
        ]),
        (nar_dir, [
            "asof_narratives_5m.jsonl",
            "narrative_change_events.jsonl",
            "selected_asof_contexts.md",
            "big_picture_market_story.md",
            "phase_a_narrative_manifest.json",
            "phase_a_narrative_hashes.json",
        ]),
    ):
        for n in names:
            p = d / n
            files[n] = {"path": str(p), "exists": p.is_file(), "sha256": _sha_file(p)}
    bp_hashes = json.loads((bp_dir / "phase_a_hashes.json").read_text()) if (bp_dir / "phase_a_hashes.json").is_file() else {}
    nar_hashes = json.loads((nar_dir / "phase_a_narrative_hashes.json").read_text()) if (nar_dir / "phase_a_narrative_hashes.json").is_file() else {}
    verify = {}
    for k, exp in bp_hashes.items():
        verify[f"bp_{k}"] = _sha_file(bp_dir / k) == exp
    for k, exp in nar_hashes.items():
        verify[f"nar_{k}"] = _sha_file(nar_dir / k) == exp
    cols: list[str] = []
    mp = bp_dir / "upper_lower_landscape_metrics.csv"
    if mp.is_file():
        with mp.open(encoding="utf-8", newline="") as f:
            r = next(csv.DictReader(f), None)
            if r:
                cols = list(r.keys())
    return {
        "version": NARRATIVE_VERSION,
        "files": files,
        "hash_verify": verify,
        "metrics_csv_columns": cols,
    }


def load_metrics_index(bp_dir: Path) -> dict[str, dict]:
    idx = {}
    p = bp_dir / "upper_lower_landscape_metrics.csv"
    with p.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            idx[row["asof_utc"]] = row
    return idx


def load_context_index(bp_dir: Path) -> dict[str, dict]:
    idx = {}
    with (bp_dir / "full_landscape_context_5m.jsonl").open(encoding="utf-8") as f:
        for line in f:
            c = json.loads(line)
            idx[c["asof_utc"]] = c
    return idx


def gap_reconciliation_row(asof: str, ctx: dict, metrics: dict, nar: dict | None) -> dict:
    def ctx_max(side: str) -> float:
        gaps = (ctx.get(f"{side}_landscape") or {}).get("gaps") or []
        return max((g.get("gap_width", 0) for g in gaps), default=0.0)

    row = {
        "asof_utc": asof,
        "price": ctx.get("price"),
        "lower_gap_landscape_max_metrics": float(metrics.get("lower_largest_gap") or 0),
        "upper_gap_landscape_max_metrics": float(metrics.get("upper_largest_gap") or 0),
        "lower_gap_context_truncated_max": ctx_max("lower"),
        "upper_gap_context_truncated_max": ctx_max("upper"),
        "lower_gap_narrative": (nar or {}).get("lower_landscape", {}).get("largest_gap"),
        "upper_gap_narrative": (nar or {}).get("upper_landscape", {}).get("largest_gap"),
        "lower_mismatch": abs(ctx_max("lower") - float(metrics.get("lower_largest_gap") or 0)) > 1e-9,
        "upper_mismatch": abs(ctx_max("upper") - float(metrics.get("upper_largest_gap") or 0)) > 1e-9,
    }
    return row


def stream_pool_row(landscape_jsonl: Path, asof: str) -> dict | None:
    with landscape_jsonl.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            if row["asof_utc"] == asof:
                return row
    return None


def gap_boundary_evidence(asof: str, members: list[dict], price: float) -> list[dict]:
    out = []
    for side in ("lower", "upper"):
        pools = [
            {"bottom": float(m["lower_bound"]), "top": float(m["upper_bound"]), "pool_id": m["pool_id"]}
            for m in members
            if m.get("side") == side
        ]
        clusters = merge_clusters_simple(pools)
        gaps = cluster_gaps_from_intervals([(c["bottom"], c["top"]) for c in clusters])
        if not gaps:
            continue
        biggest = max(gaps, key=lambda g: g["gap_width"])
        out.append(
            {
                "asof_utc": asof,
                "side": side,
                "definition": "GAP_LANDSCAPE_MAX",
                "gap_bottom": biggest["gap_bottom"],
                "gap_top": biggest["gap_top"],
                "gap_width": biggest["gap_width"],
                "gap_width_pct": biggest["gap_width"] / price * 100 if price else None,
                "cluster_count": len(clusters),
                "active_pool_ids": len(pools),
            }
        )
    return out


def origin_counts(members: list[dict], side: str) -> dict[str, int]:
    ids = [m["pool_id"] for m in members if m.get("side") == side]
    return {
        "active_original_id_count": len(ids),
        "origin_bp_v1_count": len({origin_key_bp_v1(i) for i in ids}),
        "origin_logical_v2_count": len({origin_key_logical_v2(i) for i in ids}),
    }


def ema_warmup_audit(bp_dir: Path) -> dict[str, Any]:
    rows = list(csv.DictReader((bp_dir / "price_ema_baseline.csv").open(encoding="utf-8")))
    first = rows[0] if rows else {}
    ready_idx = next((i for i, r in enumerate(rows) if r.get("ema200")), None)
    ready_row = rows[ready_idx] if ready_idx is not None else None
    return {
        "finding": "EMA200 computed only over in-window 5m grid, not over full warmup-loaded candles.",
        "evidence": {
            "first_asof": first.get("asof_utc"),
            "first_regime": first.get("regime"),
            "first_ema200": first.get("ema200"),
            "first_ready_ema200_asof": ready_row.get("asof_utc") if ready_row else None,
            "bars_until_ema200": ready_idx,
            "required_bars_5m": 200,
            "warmup_loaded_in_bp_engine": "WARMUP_START=2026-04-01 but ema_5m_on_grid uses window slice only",
        },
        "verdict": "EMA_WARMUP_WINDOW_SLICE_NOT_CAUSAL_WARMUP" if first.get("regime") == "not_ready" else "PARTIAL",
        "recommendation": "For narrative, use EMA from series including pre-window closes without using future data.",
    }


def filter_events(events: list[dict]) -> tuple[list[dict], dict]:
    """Dedup for story renderer only."""
    filtered: list[dict] = []
    stats = defaultdict(int)
    last_touch: dict[str, str] = {}
    last_union: dict[str, tuple[float, str]] = {}

    for e in events:
        t = e["asof_utc"]
        typ = e["type"]
        stats["raw"] += 1
        if typ == "ZONE_TOUCH":
            pid = e.get("pool_id", "")
            prev = last_touch.get(pid)
            if prev and (parse_iso(t) - parse_iso(prev)).total_seconds() < 1800:
                stats["dedup_touch"] += 1
                continue
            last_touch[pid] = t
            filtered.append(e)
            continue
        if typ in ("LOWER_UNION_CHANGE_60M", "UPPER_UNION_CHANGE_60M"):
            key = typ
            delta = float(e.get("delta") or 0)
            prev = last_union.get(key)
            if prev and abs(prev[0] - delta) < 1e-10 and (parse_iso(t) - parse_iso(prev[1])).total_seconds() < 3600:
                stats["dedup_union"] += 1
                continue
            last_union[key] = (delta, t)
            filtered.append(e)
            continue
        if typ in (
            "SESSION_START",
            "REGIME_CHANGE",
            "STATE_ENTER",
            "POOL_PUBLICATION",
            "BRIDGE_CANDIDATE",
            "NEW_TARGET_ZONE",
            "LOWER_GAP_CHANGE_60M",
            "UPPER_GAP_CHANGE_60M",
        ):
            filtered.append(e)
        else:
            stats["dropped_other"] += 1
    stats["filtered"] = len(filtered)
    return filtered, dict(stats)


def enrich_context(ctx: dict, metrics: dict, zones: dict[str, dict]) -> dict:
    asof = ctx["asof_utc"]
    price = float(ctx["price"])
    up_z = [zones[z] for z in ctx.get("target_zones_upper", []) if z in zones][:4]
    lo_z = [zones[z] for z in ctx.get("target_zones_lower", []) if z in zones][:4]
    return {
        "asof_utc": asof,
        "price": price,
        "regime": ctx.get("regime"),
        "gap_canonical": {
            "lower_GAP_LANDSCAPE_MAX": float(metrics.get("lower_largest_gap") or 0),
            "upper_GAP_LANDSCAPE_MAX": float(metrics.get("upper_largest_gap") or 0),
            "lower_CONTEXT_TRUNCATED_MAX": max(
                (g.get("gap_width", 0) for g in (ctx.get("lower_landscape") or {}).get("gaps") or []), default=0
            ),
        },
        "metrics": {
            "upper_pool_count": metrics.get("upper_pool_count"),
            "lower_pool_count": metrics.get("lower_pool_count"),
            "upper_origins_bp_v1": metrics.get("upper_origins"),
            "lower_origins_bp_v1": metrics.get("lower_origins"),
            "upper_union": metrics.get("upper_union"),
            "lower_union": metrics.get("lower_union"),
            "upper_max_overlap": metrics.get("upper_max_overlap"),
            "lower_max_overlap": metrics.get("lower_max_overlap"),
        },
        "zones_watch": {
            "upper": [
                {
                    "zone_id": z["zone_id"],
                    "bottom": z["bottom"],
                    "top": z["top"],
                    "pool_ids": z.get("pool_ids", [])[:6],
                    "role": z.get("role"),
                }
                for z in up_z
            ],
            "lower": [
                {
                    "zone_id": z["zone_id"],
                    "bottom": z["bottom"],
                    "top": z["top"],
                    "pool_ids": z.get("pool_ids", [])[:6],
                    "role": z.get("role"),
                }
                for z in lo_z
            ],
        },
        "bands": {
            "upper": (ctx.get("upper_landscape") or {}).get("bands"),
            "lower": (ctx.get("lower_landscape") or {}).get("bands"),
        },
        "data_gaps": ["full_cluster_list_not_in_context_jsonl"],
    }


def story_chapter_de(title: str, start: str, end: str, bullets: list[str]) -> str:
    lines = [f"### {title}", f"**Zeitraum:** {start} → {end}", ""]
    for b in bullets:
        lines.append(f"- {b}")
    lines.append("")
    return "\n".join(lines)


def build_market_story_v2(
    enriched: dict[str, dict],
    filtered_events: list[dict],
    zones: dict[str, dict],
    gap_rows: list[dict],
) -> str:
    cuts = sorted(enriched.keys())
    t0 = cuts[0]
    e0 = enriched[t0]
    lines = [
        "# Big Picture Marktgeschichte v2 (Modus A, Audit-korrigiert)",
        "",
        "Gaps in diesem Text verwenden **GAP_LANDSCAPE_MAX** aus `upper_lower_landscape_metrics.csv`. "
        "Narrative v1 nutzte fälschlich das Maximum der **ersten fünf** gespeicherten Kontext-Gaps.",
        "",
        story_chapter_de(
            "A) Ausgangslage",
            t0,
            t0,
            [
                f"Preis {e0['price']:.6f} USDT; Regime {e0['regime']}.",
                f"Upper: {e0['metrics']['upper_pool_count']} ACTIVE-IDs, Union {float(e0['metrics']['upper_union']):.6f}, "
                f"größte Landschafts-Gap (Lower/Upper) {e0['gap_canonical']['lower_GAP_LANDSCAPE_MAX']:.6f} / "
                f"{e0['gap_canonical']['upper_GAP_LANDSCAPE_MAX']:.6f}.",
                f"Lower-Origins (BP v1-Zählung): {e0['metrics']['lower_origins_bp_v1']} — zählt Micro/Normal getrennt pro Side, nicht pro Timestamp.",
            ],
        ),
    ]

    # downtrend section - events 14-16
    ev_15 = [e for e in filtered_events if e["asof_utc"].startswith("2026-09-15")]
    pub_15 = sum(1 for e in ev_15 if e["type"] == "POOL_PUBLICATION")
    lines.append(
        story_chapter_de(
            "B) Abwärtstrend und C) Lower-Landschaft",
            "2026-09-15T00:00:00Z",
            "2026-09-16T18:00:00Z",
            [
                f"Am 15.09. {pub_15} Publikations-Ticks mit Pool-Births (gefiltertes Eventlog).",
                "Lower-Union und Lower-Gaps ändern sich in `rolling_30_60_120m_changes.csv` — siehe Enriched-Kontexte.",
                "Zielzone tz_db55302f28a662cf (0.078059–0.078310) ab 15.09. ~19:00 in Zonenkatalog; Modus A: mögliche untere Region, kein Boden.",
            ],
        )
    )

    e_16 = enriched.get("2026-09-16T18:00:00Z") or enriched.get("2026-09-16T17:45:00Z")
    if e_16:
        lz = e_16["zones_watch"]["lower"]
        lines.append(
            story_chapter_de(
                "F) Tiefe Zielzonen am Tiefbereich (As-of, nicht Outcome)",
                "2026-09-16T16:00:00Z",
                "2026-09-16T18:00:00Z",
                [
                    f"Preis @18:00: {e_16['price']:.6f}; Lower-Gap (kanonisch) {e_16['gap_canonical']['lower_GAP_LANDSCAPE_MAX']:.6f}.",
                    f"Beobachtete Lower-Zonen: " + ", ".join(
                        f"{z['zone_id']} [{z['bottom']:.6f}–{z['top']:.6f}]" for z in lz[:3]
                    )
                    if lz
                    else "keine in Watchlist",
                    "LOWER_REBUILD_WEAKENING in States möglich — neutral, nicht REVERSAL_CONFIRMATION.",
                ],
            )
        )

    e_end = enriched.get("2026-09-18T14:40:00Z")
    if e_end:
        lines.append(
            story_chapter_de(
                "H) Obere Rotation / I) Lower-Bridges im Aufwärtstrend",
                "2026-09-17T00:00:00Z",
                "2026-09-18T14:40:00Z",
                [
                    f"Endpreis {e_end['price']:.6f}; Upper-Pools {e_end['metrics']['upper_pool_count']}, Lower {e_end['metrics']['lower_pool_count']}.",
                    "Bridge-Kandidaten nur aus `bridge_candidate_audit.csv` mit record_type=bridge zitieren.",
                ],
            )
        )

    mism = sum(1 for r in gap_rows if r["lower_mismatch"] or r["upper_mismatch"])
    lines.append(
        story_chapter_de(
            "J) Widersprüchliche Beobachtungen",
            WINDOW_START,
            WINDOW_END,
            [
                f"{mism} von {len(gap_rows)} As-of-Zeilen: Kontext-Truncation-Gap ≠ Metrik-GAP_LANDSCAPE_MAX.",
                "Origin-Feld lower_origins/upper_origins ist keine Gesamtmarkt-Ursprungsvielfalt, sondern BP-v1-Schlüssel (max ~2 pro Side).",
                "EMA200 'nicht bereit' am Fensterstart: Fenster-interne EMA-Serie ohne eingebettete Vorgeschichte.",
            ],
        )
    )
    lines.append(f"\nGefilterte Struktur-Events: {len(filtered_events)} (Raw-Log unverändert in Phase-Narrative-Ordner).")
    return "\n".join(lines)


def selected_contexts_v2(enriched: dict[str, dict], narratives: dict[str, dict]) -> str:
    lines = ["# Ausgewählte As-of-Schnitte v2\n"]
    for key in AUDIT_CUTS:
        e = enriched.get(key)
        if not e:
            tgt = parse_iso(key)
            e = min(enriched.values(), key=lambda x: abs((parse_iso(x["asof_utc"]) - tgt).total_seconds()))
        lines.append(f"## {key} (aufgelöst {e['asof_utc']})\n")
        lines.append(
            f"Preis **{e['price']:.6f}** | Regime **{e['regime']}** | "
            f"Lower-Gap kanonisch **{e['gap_canonical']['lower_GAP_LANDSCAPE_MAX']:.6f}** "
            f"(Kontext-Truncated: {e['gap_canonical']['lower_CONTEXT_TRUNCATED_MAX']:.6f})\n"
        )
        for z in e["zones_watch"]["lower"][:2]:
            lines.append(
                f"- Lower-Ziel {z['zone_id']}: {z['bottom']:.6f}–{z['top']:.6f}, Pools: {', '.join(z['pool_ids'][:2])}…\n"
            )
        nar = narratives.get(e["asof_utc"], {})
        if nar.get("narrative_de"):
            lines.append(f"*Hinweis Narrative v1 (Gap-Feld ggf. truncated):* {nar['narrative_de'][:400]}…\n")
    return "\n".join(lines)
