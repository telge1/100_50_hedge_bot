"""Metadata checks and resumable downloads. Existing raw files are not rewritten."""

from __future__ import annotations

import gzip
import os
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from src.dlr_p4.io_util import sha256_file

USER_AGENT = "dlr-p4-research"


def url_for(template: str, day: str) -> str:
    return template.format(date=day)


def head(url: str, timeout: int = 60) -> dict:
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            length = response.headers.get("Content-Length")
            return {
                "available": response.status == 200,
                "status": response.status,
                "bytes": None if length is None else int(length),
                "error": None,
            }
    except urllib.error.HTTPError as exc:
        return {"available": False, "status": exc.code, "bytes": None, "error": str(exc)}
    except Exception as exc:
        return {"available": False, "status": None, "bytes": None, "error": type(exc).__name__}


def inventory_row(day: str, role: str, orderbook_url: str, trade_url: str, orderbook_path: Path, trade_path: Path, head_fn=head) -> dict:
    book = head_fn(orderbook_url)
    trade = head_fn(trade_url)
    local_book = orderbook_path.is_file()
    local_trade = trade_path.is_file()
    estimate = 0
    if not local_book and book["bytes"]:
        estimate += book["bytes"]
    if not local_trade and trade["bytes"]:
        estimate += trade["bytes"]
    status = "AVAILABLE" if book["available"] and trade["available"] else "UNAVAILABLE"
    return {
        "date": day,
        "role": role,
        "orderbook_archive_available": book["available"],
        "orderbook_archive_url": orderbook_url,
        "orderbook_archive_size": book["bytes"],
        "orderbook_depth": 200,
        "public_trade_archive_available": trade["available"],
        "public_trade_archive_url": trade_url,
        "public_trade_archive_size": trade["bytes"],
        "already_available_locally": local_book and local_trade,
        "estimated_download_bytes": estimate,
        "previous_research_exposure": "LISTING_METADATA_ONLY_NO_DLR_FEATURE_STUDY",
        "availability_status": status,
        "head_error": book["error"] or trade["error"],
    }


def _reject_bad_archive(path: Path) -> None:
    """Use the file magic. A resume file ends in .part, so the suffix is not the archive type."""
    with path.open("rb") as handle:
        magic = handle.read(4)
    if magic.startswith(b"PK"):
        with zipfile.ZipFile(path) as handle:
            bad = handle.testzip()
        if bad:
            raise ValueError(f"bad zip member {bad}")
        return
    if magic.startswith(b"\x1f\x8b"):
        with gzip.open(path, "rb") as handle:
            while handle.read(1024 * 1024):
                pass
        return
    raise ValueError(f"unrecognized archive magic {magic!r}")


def _promote_complete_part(part: Path, dest: Path) -> dict | None:
    """A finished valid archive does not need another request. quote-saver answers 416 at EOF."""
    if not part.is_file() or part.stat().st_size == 0:
        return None
    try:
        _reject_bad_archive(part)
    except Exception:
        return None
    os.replace(part, dest)
    return {"path": str(dest), "bytes": dest.stat().st_size, "sha256": sha256_file(dest), "downloaded": True}


def download(url: str, dest: Path, counter: dict, limit: int, retries: int = 3) -> dict:
    """Resume a partial file. Count every received byte, including a failed attempt."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file():
        return {"path": str(dest), "bytes": dest.stat().st_size, "sha256": sha256_file(dest), "downloaded": False}
    part = dest.with_name(dest.name + ".part")
    promoted = _promote_complete_part(part, dest)
    if promoted:
        return promoted
    last_error = None
    for attempt in range(retries):
        try:
            existing = part.stat().st_size if part.is_file() else 0
            headers = {"User-Agent": USER_AGENT}
            if existing:
                headers["Range"] = f"bytes={existing}-"
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=120) as response:
                status = getattr(response, "status", 200)
                if status == 200 and existing:
                    part.unlink()
                    existing = 0
                expected = response.headers.get("Content-Length")
                if status == 206 and expected is not None:
                    expected_total = existing + int(expected)
                elif expected is not None and status == 200:
                    expected_total = int(expected)
                else:
                    expected_total = None
                mode = "ab" if existing and status == 206 else "wb"
                with part.open(mode) as handle:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        if counter["bytes"] + len(chunk) > limit:
                            raise RuntimeError("download limit reached")
                        handle.write(chunk)
                        counter["bytes"] += len(chunk)
            if expected_total is not None and part.stat().st_size != expected_total:
                raise ValueError(f"size {part.stat().st_size} != {expected_total}")
            _reject_bad_archive(part)
            os.replace(part, dest)
            return {"path": str(dest), "bytes": dest.stat().st_size, "sha256": sha256_file(dest), "downloaded": True}
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code == 416:
                promoted = _promote_complete_part(part, dest)
                if promoted:
                    return promoted
                if part.is_file():
                    part.unlink()
            time.sleep(5 * (attempt + 1))
        except Exception as exc:
            last_error = exc
            promoted = _promote_complete_part(part, dest)
            if promoted:
                return promoted
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"download failed for {url}: {last_error}")
