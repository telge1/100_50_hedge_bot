"""Parse Bybit archive JSONL levels into integer ticks. Streaming, one record at a time."""

from __future__ import annotations

import json
import zipfile

from .conventions import PRICE_SCALE_INT as PRICE_SCALE


def parse_price_ticks(text: str) -> int | None:
    sign = 1
    if text.startswith("-"):
        sign = -1
        text = text[1:]
    if "." not in text:
        if not text.isdigit():
            return None
        return sign * int(text) * PRICE_SCALE
    whole, frac = text.split(".", 1)
    if not frac.isdigit() or (whole and not whole.isdigit()):
        return None
    if len(frac) > 5:
        return None
    return sign * (int(whole or "0") * PRICE_SCALE + int(frac.ljust(5, "0")))


def parse_qty(text: str) -> int | None:
    if text.startswith("-"):
        rest = text[1:]
        parsed = parse_qty(rest)
        if parsed is None:
            return None
        return -parsed
    if any(ch in text for ch in ".eE"):
        return None
    if not text.isdigit():
        return None
    return int(text)


def parse_levels(raw) -> list[tuple[int, int]] | None:
    out = []
    for item in raw or []:
        price = parse_price_ticks(str(item[0]))
        qty = parse_qty(str(item[1]))
        if price is None or qty is None:
            return None
        out.append((price, qty))
    return out


def event_from_record(rec: dict) -> dict | None:
    cts = rec.get("cts")
    ts = rec.get("ts")
    if ts is None:
        return None
    data = rec.get("data") or {}
    bids = parse_levels(data.get("b"))
    asks = parse_levels(data.get("a"))
    if bids is None or asks is None:
        return {
            "type": "invalid",
            "ts": int(ts),
            "cts": None if cts is None else int(cts),
            "event_ms": int(cts if cts is not None else ts),
            "u": int(data.get("u") or 0),
            "seq": int(data.get("seq") or 0),
            "bids": [],
            "asks": [],
        }
    event_ms = int(cts if cts is not None else ts)
    return {
        "type": rec.get("type"),
        "ts": int(ts),
        "cts": None if cts is None else int(cts),
        "event_ms": event_ms,
        "u": int(data.get("u") or 0),
        "seq": int(data.get("seq") or 0),
        "bids": bids,
        "asks": asks,
    }


def iter_archive(path: str):
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        if len(names) != 1:
            raise RuntimeError(f"expected one zip member, found {names}")
        with zf.open(names[0], "r") as handle:
            for line in handle:
                if not line.strip():
                    continue
                event = event_from_record(json.loads(line))
                if event is not None:
                    yield event
