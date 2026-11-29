"""Independent raw-data check for the DOGEUSDT 2026-11-27 pilot.

Does not modify DLR-P2. The reference sums do not call the DLR resistance function.
Path A below only replays the existing book so the two results can be compared.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import zipfile
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.dlr_p2.book import BookStats, ResearchBook
from src.dlr_p2.parse import parse_levels

AUDIT = Path(__file__).resolve().parent
ZIP_PATH = ROOT / "data/raw/dlr_p2/2026-11-27_DOGEUSDT_ob200.data.zip"
TRADE_CSV = ROOT / "data/processed/dlr_p2/dogeusdt_trades_2026-11-27.csv"
PARQUET = ROOT / "results/dlr_p2/liquidity_resistance_1s.parquet"
P2_AUDIT = ROOT / "results/dlr_p2/orderbook_reconstruction_audit.json"
INSTRUMENT = Path("/tmp/doge_instrument.json")

TICK = Decimal("0.00001")
DISTANCES = (
    ("0.10", Decimal("0.001")),
    ("0.25", Decimal("0.0025")),
    ("0.50", Decimal("0.005")),
    ("0.75", Decimal("0.0075")),
    ("1.00", Decimal("0.01")),
    ("1.50", Decimal("0.015")),
    ("2.00", Decimal("0.02")),
)
DAY0 = datetime(2026, 11, 27, tzinfo=timezone.utc)
DAY0_MS = int(DAY0.timestamp() * 1000)
WINDOWS = (
    ("14:30-14:45", 14 * 3600 + 30 * 60, 14 * 3600 + 45 * 60),
    ("21:15-21:30", 21 * 3600 + 15 * 60, 21 * 3600 + 30 * 60),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def money(value: Decimal) -> str:
    return format(value, "f")


class RefBook:
    """Absolute level quantities. A delta replaces the level. Zero deletes it."""

    def __init__(self) -> None:
        self.bids: dict[Decimal, Decimal] = {}
        self.asks: dict[Decimal, Decimal] = {}

    def apply_snapshot(self, bids, asks) -> None:
        self.bids = {Decimal(p): Decimal(q) for p, q in bids if Decimal(q) > 0}
        self.asks = {Decimal(p): Decimal(q) for p, q in asks if Decimal(q) > 0}

    def apply_delta(self, bids, asks) -> None:
        self._apply_side(self.bids, bids)
        self._apply_side(self.asks, asks)

    @staticmethod
    def _apply_side(side: dict[Decimal, Decimal], updates) -> None:
        for price_text, qty_text in updates:
            price = Decimal(price_text)
            qty = Decimal(qty_text)
            if qty == 0:
                side.pop(price, None)
            else:
                side[price] = qty


def bounds(mid: Decimal, distance: Decimal) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    upper = mid * (1 + distance)
    lower = mid * (1 - distance)
    ask_limit = (upper / TICK).to_integral_value(ROUND_FLOOR) * TICK
    bid_limit = (lower / TICK).to_integral_value(ROUND_CEILING) * TICK
    return upper, lower, ask_limit, bid_limit


def resistance(book: RefBook, mid: Decimal, distance: Decimal) -> dict:
    upper, lower, ask_limit, bid_limit = bounds(mid, distance)
    asks = [(p, q) for p, q in book.asks.items() if p <= ask_limit]
    bids = [(p, q) for p, q in book.bids.items() if p >= bid_limit]
    ask_notional = sum((p * q for p, q in asks), Decimal(0))
    bid_notional = sum((p * q for p, q in bids), Decimal(0))
    far_ask = max(book.asks) if book.asks else None
    far_bid = min(book.bids) if book.bids else None
    return {
        "upper_exact": money(upper),
        "lower_exact": money(lower),
        "ask_inclusive_tick": money(ask_limit),
        "bid_inclusive_tick": money(bid_limit),
        "ask_levels": len(asks),
        "bid_levels": len(bids),
        "ask_quantity": money(sum((q for _p, q in asks), Decimal(0))),
        "bid_quantity": money(sum((q for _p, q in bids), Decimal(0))),
        "ask_notional_usdt": money(ask_notional),
        "bid_notional_usdt": money(bid_notional),
        "ask_complete": far_ask is not None and far_ask >= ask_limit,
        "bid_complete": far_bid is not None and far_bid <= bid_limit,
    }


def dlr_maps(book: ResearchBook) -> tuple[dict[Decimal, Decimal], dict[Decimal, Decimal]]:
    bids = {Decimal(price) * TICK: Decimal(qty) for price, qty in book.bids.items()}
    asks = {Decimal(price) * TICK: Decimal(qty) for price, qty in book.asks.items()}
    return bids, asks


def find_jumps() -> dict[int, dict]:
    import pyarrow.parquet as pq

    table = pq.read_table(
        PARQUET,
        columns=["timestamp_ms", "book_valid", "mid_price", "resistance_up_100", "resistance_down_100"],
    )
    valid = table.column("book_valid").to_pylist()
    up = table.column("resistance_up_100").to_pylist()
    down = table.column("resistance_down_100").to_pylist()
    chosen: dict[int, dict] = {}
    for label, start, end in WINDOWS:
        candidates = []
        for idx in range(start, end - 1):
            if not (valid[idx] and valid[idx + 1]):
                continue
            if up[idx] is None or up[idx + 1] is None or down[idx] is None or down[idx + 1] is None:
                continue
            d_up = up[idx + 1] - up[idx]
            d_down = down[idx + 1] - down[idx]
            metric = "ask_plus_1pct" if abs(d_up) >= abs(d_down) else "bid_minus_1pct"
            magnitude = max(abs(d_up), abs(d_down))
            candidates.append((magnitude, idx, metric, d_up, d_down, up[idx], up[idx + 1], down[idx], down[idx + 1]))
        candidates.sort(key=lambda item: (-item[0], item[1]))
        for rank, item in enumerate(candidates[:3], start=1):
            _mag, idx, metric, d_up, d_down, up0, up1, down0, down1 = item
            chosen[idx] = {
                "window": label,
                "rank": rank,
                "second_index": idx,
                "from_utc": datetime.fromtimestamp((DAY0_MS + idx * 1000) / 1000, timezone.utc).isoformat(),
                "to_utc": datetime.fromtimestamp((DAY0_MS + (idx + 1) * 1000) / 1000, timezone.utc).isoformat(),
                "largest_side": metric,
                "parquet_ask_before": up0,
                "parquet_ask_after": up1,
                "parquet_ask_change": d_up,
                "parquet_bid_before": down0,
                "parquet_bid_after": down1,
                "parquet_bid_change": d_down,
            }
    return chosen


def decompose(old: RefBook, new: RefBook, old_mid: Decimal, new_mid: Decimal, side: str) -> dict:
    _u0, _l0, old_ask, old_bid = bounds(old_mid, Decimal("0.01"))
    _u1, _l1, new_ask, new_bid = bounds(new_mid, Decimal("0.01"))
    old_book = old.asks if side == "ask" else old.bids
    new_book = new.asks if side == "ask" else new.bids
    old_limit = old_ask if side == "ask" else old_bid
    new_limit = new_ask if side == "ask" else new_bid

    def inside(price: Decimal, limit: Decimal) -> bool:
        return price <= limit if side == "ask" else price >= limit

    old_band = {p: q for p, q in old_book.items() if inside(p, old_limit)}
    new_band = {p: q for p, q in new_book.items() if inside(p, new_limit)}
    old_r = sum((p * q for p, q in old_band.items()), Decimal(0))
    new_r = sum((p * q for p, q in new_band.items()), Decimal(0))
    qty_change = Decimal(0)
    added = Decimal(0)
    removed = Decimal(0)
    window_shift = Decimal(0)
    for price in set(old_band) | set(new_band):
        in_old_book = price in old_book
        in_new_book = price in new_book
        q_old = old_book.get(price, Decimal(0))
        q_new = new_book.get(price, Decimal(0))
        in_old = price in old_band
        in_new = price in new_band
        if in_old and in_new:
            qty_change += price * (q_new - q_old)
        elif in_new and not in_old_book:
            added += price * q_new
        elif in_old and not in_new_book:
            removed += price * q_old
        elif in_old_book and in_new_book and in_new and not in_old:
            window_shift += price * q_old
            qty_change += price * (q_new - q_old)
        elif in_old_book and in_new_book and in_old and not in_new:
            window_shift -= price * q_new
            qty_change += price * (q_new - q_old)
    total = qty_change + added - removed + window_shift
    return {
        "old_limit": money(old_limit),
        "new_limit": money(new_limit),
        "old_notional_usdt": money(old_r),
        "new_notional_usdt": money(new_r),
        "change_usdt": money(new_r - old_r),
        "qty_change_inside_or_crossing_usdt": money(qty_change),
        "added_levels_usdt": money(added),
        "removed_levels_usdt": money(removed),
        "window_shift_usdt": money(window_shift),
        "components_sum_to_change": total == (new_r - old_r),
        "cause_split": "Level-2 zeigt nur die neue absolute Menge je Preis. Ausführung und Storno sind daraus nicht getrennt ablesbar.",
    }


def levels_payload(book: RefBook) -> dict:
    bids = sorted(book.bids.items(), reverse=True)
    asks = sorted(book.asks.items())
    return {
        "bid_levels": [[money(p), money(q)] for p, q in bids],
        "ask_levels": [[money(p), money(q)] for p, q in asks],
        "best_bid": money(bids[0][0]),
        "best_ask": money(asks[0][0]),
        "mid": money((bids[0][0] + asks[0][0]) / 2),
    }


def main() -> None:
    jumps = find_jumps()
    jump_indexes = set(jumps)
    checksums = {"zip_sha256": sha256_file(ZIP_PATH), "zip_bytes": ZIP_PATH.stat().st_size}

    ref = RefBook()
    dlr = ResearchBook()
    dlr_stats = BookStats()
    snapshot_raw = b""
    snapshot_obj = None
    delta_lines: list[bytes] = []
    first_delta_demo = None
    deletes_in_first_100 = []
    mismatch_count = 0
    first_mismatches = []
    applied = 0
    u_prev = None
    u_breaks = 0
    after_100_ref = None
    after_100_dlr_bids = None
    after_100_dlr_asks = None

    with zipfile.ZipFile(ZIP_PATH) as archive:
        member = archive.namelist()[0]
        checksums["zip_member"] = member
        with archive.open(member, "r") as handle:
            for raw in handle:
                if not raw.strip():
                    continue
                record = json.loads(raw)
                kind = record.get("type")
                data = record.get("data") or {}
                if snapshot_obj is None:
                    if kind != "snapshot":
                        raise RuntimeError("first record is not a snapshot")
                    snapshot_raw = raw
                    snapshot_obj = record
                    ref.apply_snapshot(data.get("b") or [], data.get("a") or [])
                    parsed_b = parse_levels(data.get("b"))
                    parsed_a = parse_levels(data.get("a"))
                    dlr.apply_snapshot(parsed_b, parsed_a, int(data["u"]), int(data["seq"]), int(record["cts"]), abs(int(record["ts"]) - int(record["cts"])), dlr_stats)
                    u_prev = int(data["u"])
                    applied = 1
                    continue
                if len(delta_lines) < 100:
                    delta_lines.append(raw)
                    if first_delta_demo is None and (data.get("b") or []):
                        price, qty = data["b"][0]
                        first_delta_demo = {
                            "price": price,
                            "snapshot_quantity": money(ref.bids.get(Decimal(price), Decimal("-1"))),
                            "delta_quantity": qty,
                            "sum_if_wrongly_added": money(ref.bids.get(Decimal(price), Decimal(0)) + Decimal(qty)),
                        }
                    for side_name, updates, side_map in (
                        ("bid", data.get("b") or [], ref.bids),
                        ("ask", data.get("a") or [], ref.asks),
                    ):
                        for price, qty in updates:
                            if Decimal(qty) == 0:
                                deletes_in_first_100.append({"side": side_name, "price": price, "was_present": Decimal(price) in side_map})
                event_ms = int(record["cts"])
                ref.apply_delta(data.get("b") or [], data.get("a") or [])
                if len(delta_lines) == 1 and first_delta_demo is not None and "replaced_not_added" not in first_delta_demo:
                    shown = Decimal(first_delta_demo["price"])
                    first_delta_demo["quantity_immediately_after_first_delta"] = money(ref.bids.get(shown, Decimal("-1")))
                    first_delta_demo["replaced_not_added"] = ref.bids.get(shown) == Decimal(first_delta_demo["delta_quantity"])
                parsed_b = parse_levels(data.get("b"))
                parsed_a = parse_levels(data.get("a"))
                dlr.apply_delta(parsed_b, parsed_a, int(data["u"]), int(data["seq"]), event_ms, abs(int(record["ts"]) - int(record["cts"])), dlr_stats)
                u_now = int(data["u"])
                if u_prev is not None and u_now != u_prev + 1:
                    u_breaks += 1
                u_prev = u_now
                applied += 1
                if applied <= 101 or applied % 5000 == 0:
                    bids_dlr, asks_dlr = dlr_maps(dlr)
                    if bids_dlr != ref.bids or asks_dlr != ref.asks:
                        mismatch_count += 1
                        if len(first_mismatches) < 5:
                            first_mismatches.append({"applied_events": applied, "u": u_now})
                # After an event at or beyond the next second, the start state of idx+1 is not yet
                # stored here. Capture when the first event of the following second arrives, before
                # that event is applied. The loop above already applied it. Capture at the boundary
                # by saving a copy before apply instead.
                if applied == 101:
                    after_100_ref = RefBook()
                    after_100_ref.bids = dict(ref.bids)
                    after_100_ref.asks = dict(ref.asks)
                    after_100_dlr_bids, after_100_dlr_asks = dlr_maps(dlr)

    if after_100_ref is None:
        raise RuntimeError("the archive does not contain 100 deltas after the snapshot")
    jump_states = replay_jump_boundaries(jump_indexes)

    write_snapshot(snapshot_obj, snapshot_raw, checksums)
    write_deltas(delta_lines)
    write_snapshot_csv(snapshot_obj)
    write_reconstructed_csv(after_100_ref, after_100_dlr_bids, after_100_dlr_asks)
    calc = write_calculation(
        snapshot_obj,
        first_delta_demo,
        deletes_in_first_100,
        after_100_ref,
        after_100_dlr_bids,
        after_100_dlr_asks,
        mismatch_count,
        first_mismatches,
        u_breaks,
        applied,
        dlr_stats,
    )
    write_trades()
    write_jumps(jumps, jump_states, calc)
    (AUDIT / "00_sha256.json").write_text(json.dumps(checksums, indent=2), encoding="utf-8")
    print(json.dumps({"mismatch_count": mismatch_count, "u_breaks_seen": u_breaks, "applied": applied, "jumps": len(jumps)}, indent=2))


def replay_jump_boundaries(indexes: set[int]) -> dict[int, dict]:
    """Save the book exactly at each second start, plus the raw deltas inside that second."""
    wanted_start = set(indexes)
    wanted_end = {idx + 1 for idx in indexes}
    ref = RefBook()
    saved: dict[int, dict] = {}
    lines: dict[int, list[str]] = {idx: [] for idx in indexes}
    seen_snapshot = False
    with zipfile.ZipFile(ZIP_PATH) as archive:
        with archive.open(archive.namelist()[0], "r") as handle:
            for raw in handle:
                if not raw.strip():
                    continue
                record = json.loads(raw)
                event_ms = int(record["cts"])
                if event_ms < DAY0_MS:
                    continue
                sec = (event_ms - DAY0_MS) // 1000
                if not seen_snapshot:
                    seen_snapshot = True
                    data = record["data"]
                    ref.apply_snapshot(data.get("b") or [], data.get("a") or [])
                    continue
                # Entering a new second: current book is the start state of `sec` only once
                # the first event of `sec` is seen and not yet applied.
                if sec in wanted_end or sec in wanted_start:
                    # Save start of this second if requested and not saved.
                    if sec in wanted_end or sec in wanted_start:
                        if sec not in saved and (sec in wanted_start or sec in wanted_end):
                            if sec in wanted_start or sec in wanted_end:
                                saved[sec] = levels_payload(ref)
                for idx in indexes:
                    if DAY0_MS + idx * 1000 <= event_ms < DAY0_MS + (idx + 1) * 1000:
                        lines[idx].append(raw.decode("utf-8").rstrip("\n"))
                ref.apply_delta(record["data"].get("b") or [], record["data"].get("a") or [])
                if event_ms >= DAY0_MS + (max(wanted_end) + 1) * 1000 and all(s in saved for s in wanted_end):
                    break
    # The start state of a second is the book before its first event. The loop saves it
    # when that first event is observed. Seconds with no event would be missing; these
    # windows are active. Attach delta lines to the start index.
    out = {}
    for idx in indexes:
        out[idx] = {
            "before": saved.get(idx),
            "after": saved.get(idx + 1),
            "delta_lines": lines[idx],
        }
    return out


def write_snapshot(snapshot_obj: dict, snapshot_raw: bytes, checksums: dict) -> None:
    checksums["snapshot_line_sha256"] = hashlib.sha256(snapshot_raw).hexdigest()
    checksums["snapshot_line_bytes"] = len(snapshot_raw)
    (AUDIT / "01_original_snapshot.json").write_text(
        json.dumps(snapshot_obj, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (AUDIT / "01_original_snapshot_line.sha256").write_text(
        checksums["snapshot_line_sha256"] + "  original_jsonl_line\n",
        encoding="utf-8",
    )


def write_deltas(delta_lines: list[bytes]) -> None:
    with (AUDIT / "02_original_deltas.jsonl").open("wb") as handle:
        for line in delta_lines:
            handle.write(line if line.endswith(b"\n") else line + b"\n")


def write_snapshot_csv(snapshot_obj: dict) -> None:
    data = snapshot_obj["data"]
    bids = [(Decimal(p), Decimal(q), p, q) for p, q in data["b"]]
    asks = [(Decimal(p), Decimal(q), p, q) for p, q in data["a"]]
    bids.sort(key=lambda item: item[0], reverse=True)
    asks.sort(key=lambda item: item[0])
    mid = (bids[0][0] + asks[0][0]) / 2
    rows = []
    cumulative = Decimal(0)
    for number, (price, qty, price_text, qty_text) in enumerate(bids, start=1):
        notional = price * qty
        cumulative += notional
        rows.append(("bid", number, price_text, qty_text, price, qty, notional, (price - mid) / mid * 100, cumulative))
    cumulative = Decimal(0)
    for number, (price, qty, price_text, qty_text) in enumerate(asks, start=1):
        notional = price * qty
        cumulative += notional
        rows.append(("ask", number, price_text, qty_text, price, qty, notional, (price - mid) / mid * 100, cumulative))
    with (AUDIT / "03_snapshot_levels.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["side", "level_number", "price_original", "quantity_original", "price_usdt", "quantity_base", "notional_usdt", "distance_from_mid_pct", "cumulative_notional_usdt"])
        for side, number, price_text, qty_text, price, qty, notional, distance, cumulative in rows:
            writer.writerow([side, number, price_text, qty_text, money(price), money(qty), money(notional), money(distance), money(cumulative)])


def write_reconstructed_csv(ref: RefBook, dlr_bids: dict, dlr_asks: dict) -> None:
    with (AUDIT / "04_reconstructed_book.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["side", "level_number", "price", "quantity_reference", "quantity_dlr_p2", "quantities_match"])
        for side, mapping, other in (
            ("bid", ref.bids, dlr_bids),
            ("ask", ref.asks, dlr_asks),
        ):
            ordered = sorted(mapping.items(), reverse=(side == "bid"))
            for number, (price, qty) in enumerate(ordered, start=1):
                other_qty = other.get(price)
                writer.writerow([side, number, money(price), money(qty), "" if other_qty is None else money(other_qty), other_qty == qty])


def write_calculation(snapshot_obj, first_delta_demo, deletes, ref, dlr_bids, dlr_asks, mismatches, first_mismatches, u_breaks, applied, dlr_stats) -> dict:
    data = snapshot_obj["data"]
    book = RefBook()
    book.apply_snapshot(data["b"], data["a"])
    best_bid = max(book.bids)
    best_ask = min(book.asks)
    mid = (best_bid + best_ask) / 2
    published = json.loads(P2_AUDIT.read_text(encoding="utf-8"))["first_snapshot_exact"]
    distances = {}
    for label, distance in DISTANCES:
        distances[label] = resistance(book, mid, distance)
    ask_1 = Decimal(distances["1.00"]["ask_notional_usdt"])
    published_ask = Decimal(str(published["ask_100"]))
    instrument = json.loads(INSTRUMENT.read_text(encoding="utf-8"))["result"]["list"][0]
    survived_deletes = []
    for item in deletes:
        side = ref.bids if item["side"] == "bid" else ref.asks
        if Decimal(item["price"]) in side:
            survived_deletes.append(item)
    if first_delta_demo is not None:
        price = Decimal(first_delta_demo["price"])
        first_delta_demo["quantity_of_same_price_after_100_deltas"] = money(ref.bids.get(price, Decimal("-1")))
    payload = {
        "method": "Decimal arithmetic on the raw snapshot strings. The DLR resistance function was not called.",
        "best_bid": money(best_bid),
        "best_ask": money(best_ask),
        "mid_price": money(mid),
        "spread": money(best_ask - best_bid),
        "bid_levels": len(book.bids),
        "ask_levels": len(book.asks),
        "total_bid_quantity": money(sum(book.bids.values(), Decimal(0))),
        "total_ask_quantity": money(sum(book.asks.values(), Decimal(0))),
        "total_bid_notional_usdt": money(sum((p * q for p, q in book.bids.items()), Decimal(0))),
        "total_ask_notional_usdt": money(sum((p * q for p, q in book.asks.items()), Decimal(0))),
        "largest_single_level_notional_usdt": money(max(p * q for p, q in list(book.bids.items()) + list(book.asks.items()))),
        "distances": distances,
        "comparison_with_published_dlr_p2_snapshot": {
            "published_ask_plus_1pct": published["ask_100"],
            "independent_ask_plus_1pct": money(ask_1),
            "difference_usdt": money(ask_1 - published_ask),
            "published_bid_minus_1pct": published["bid_100"],
            "independent_bid_minus_1pct": distances["1.00"]["bid_notional_usdt"],
            "published_ask_plus_2pct": published["ask_200"],
            "independent_ask_plus_2pct": distances["2.00"]["ask_notional_usdt"],
            "published_bid_minus_2pct": published["bid_200"],
            "independent_bid_minus_2pct": distances["2.00"]["bid_notional_usdt"],
        },
        "first_delta_is_absolute_quantity": first_delta_demo,
        "deletes_in_first_100_deltas": len(deletes),
        "deleted_prices_still_present_after_100": survived_deletes,
        "books_after_100_deltas_equal": ref.bids == dlr_bids and ref.asks == dlr_asks,
        "reference_levels_after_100": {"bids": len(ref.bids), "asks": len(ref.asks)},
        "dlr_levels_after_100": {"bids": len(dlr_bids), "asks": len(dlr_asks)},
        "sampled_full_book_mismatches": mismatches,
        "first_mismatches": first_mismatches,
        "u_breaks_in_stream_pass": u_breaks,
        "events_applied_in_stream_pass": applied,
        "dlr_stats_snapshots": dlr_stats.snapshots_applied,
        "dlr_stats_deltas": dlr_stats.deltas_applied,
        "instrument": {
            "source": "https://api.bybit.com/v5/market/instruments-info?category=linear&symbol=DOGEUSDT",
            "symbol": instrument["symbol"],
            "contractType": instrument["contractType"],
            "baseCoin": instrument["baseCoin"],
            "quoteCoin": instrument["quoteCoin"],
            "settleCoin": instrument["settleCoin"],
            "priceScale": instrument["priceScale"],
            "priceFilter": instrument["priceFilter"],
            "lotSizeFilter": instrument["lotSizeFilter"],
            "contract_multiplier_field_present": any(k.lower() in {"contractsize", "multiplier", "contractmultiplier"} for k in instrument),
        },
    }
    (AUDIT / "05_calculation_audit.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (AUDIT / "08_instrument_dogeusdt.json").write_text(
        json.dumps(instrument, indent=2),
        encoding="utf-8",
    )
    return payload


def write_trades() -> None:
    note = {
        "record_type": "SOURCE_STATUS",
        "original_exchange_payload": "NOT_IN_LOCAL_STORE",
        "explanation": "The local file is a ClickHouse export of orderbook_analysis.public_trades_canonical, not a Bybit publicTrade JSON message and not the public.bybit.com CSV. It is not written here as original exchange data.",
        "stored_columns": ["ts", "trade_id", "side", "price", "size", "notional"],
        "symbol_scope": "DOGEUSDT was the query filter. The export has no symbol column.",
        "notional_origin": "The live parser sets notional = price * size from Bybit fields p and v. The stored notional is therefore not an independent exchange notional field.",
        "readable_normalized_sample": "06_normalized_clickhouse_trades.csv",
    }
    (AUDIT / "06_original_public_trades.jsonl").write_text(json.dumps(note) + "\n", encoding="utf-8")
    rows = []
    with TRADE_CSV.open(newline="") as handle:
        for record in csv.DictReader(handle):
            rows.append(record)
    rows.sort(key=lambda record: record["ts"])
    sample = rows[:100]
    mismatches = 0
    with (AUDIT / "06_normalized_clickhouse_trades.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["data_origin", "ts", "trade_id", "side", "price", "size", "stored_notional", "recomputed_price_times_size", "match"])
        for record in sample:
            recomputed = Decimal(record["price"]) * Decimal(record["size"])
            stored = Decimal(record["notional"])
            match = abs(recomputed - stored) <= Decimal("0.0000001")
            mismatches += int(not match)
            writer.writerow(["clickhouse_normalized_not_exchange_raw", record["ts"], record["trade_id"], record["side"], record["price"], record["size"], record["notional"], money(recomputed), match])
    note["sample_rows"] = 100
    note["sample_notional_mismatches"] = mismatches
    note["sample_first_ts"] = sample[0]["ts"]
    note["sample_last_ts"] = sample[-1]["ts"]
    (AUDIT / "06_original_public_trades.jsonl").write_text(json.dumps(note) + "\n", encoding="utf-8")


def write_jumps(meta: dict[int, dict], states: dict[int, dict], calc: dict) -> None:
    # Trade notionals for the involved seconds from the normalized export.
    needed = set()
    for idx in meta:
        needed.add(idx)
    buckets = {idx: {"buy": Decimal(0), "sell": Decimal(0), "count": 0} for idx in needed}
    with TRADE_CSV.open(newline="") as handle:
        for record in csv.DictReader(handle):
            stamp = datetime.strptime(record["ts"], "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=timezone.utc)
            ms = int(stamp.timestamp() * 1000)
            idx = (ms - DAY0_MS) // 1000
            if idx not in buckets:
                continue
            notional = Decimal(record["notional"])
            if record["side"] == "Buy":
                buckets[idx]["buy"] += notional
            elif record["side"] == "Sell":
                buckets[idx]["sell"] += notional
            buckets[idx]["count"] += 1
    events = []
    for idx, item in sorted(meta.items()):
        state = states[idx]
        before = state["before"]
        after = state["after"]
        before_book = payload_to_book(before)
        after_book = payload_to_book(after)
        old_mid = Decimal(before["mid"])
        new_mid = Decimal(after["mid"])
        events.append({
            "window": item["window"],
            "rank_within_window": item["rank"],
            "from_utc": item["from_utc"],
            "to_utc": item["to_utc"],
            "largest_side_in_parquet": item["largest_side"],
            "parquet_values_are_dlr_p2_output": True,
            "independent_ask": decompose(before_book, after_book, old_mid, new_mid, "ask"),
            "independent_bid": decompose(before_book, after_book, old_mid, new_mid, "bid"),
            "mid_before": before["mid"],
            "mid_after": after["mid"],
            "mid_change": money(new_mid - old_mid),
            "delta_messages_between_states": len(state["delta_lines"]),
            "original_delta_lines": state["delta_lines"],
            "reconstructed_book_before": before,
            "reconstructed_book_after": after,
            "public_trades_in_same_second_normalized": {
                "origin": "clickhouse_normalized",
                "trade_count": buckets[idx]["count"],
                "aggressive_buy_notional_usdt": money(buckets[idx]["buy"]),
                "aggressive_sell_notional_usdt": money(buckets[idx]["sell"]),
                "not_a_proven_cause_of_the_book_change": True,
            },
        })
    payload = {
        "selection": "For each window, the three consecutive valid seconds with the largest absolute change of either the +1% ask notional or the -1% bid notional, using the stored P2 series only to choose the seconds. The amounts below are recomputed from the raw archive.",
        "book_states_are": "Reconstructed from the original snapshot plus every following delta. They are not original snapshot messages.",
        "events": events,
        "snapshot_ask_plus_1pct_from_independent_sum": calc["comparison_with_published_dlr_p2_snapshot"]["independent_ask_plus_1pct"],
    }
    (AUDIT / "07_liquidity_jump_audit.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


def payload_to_book(payload: dict) -> RefBook:
    book = RefBook()
    book.bids = {Decimal(p): Decimal(q) for p, q in payload["bid_levels"]}
    book.asks = {Decimal(p): Decimal(q) for p, q in payload["ask_levels"]}
    return book


if __name__ == "__main__":
    main()
