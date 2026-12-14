"""Shared deterministic I/O and hashing utilities for the scaling harness.

This module is benchmark-owned. It does not implement retrieval math; retrieval
implementations live in measure_ppr_child.py or in witness.fusion when that
production module is available.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable, Iterator, TextIO

import zstandard as zstd

SCRIPTS_DIR = Path(__file__).resolve().parent
SCALING_ROOT = SCRIPTS_DIR.parent
REPO_ROOT = SCALING_ROOT.parent.parent
RUNTIME_DIR = SCALING_ROOT / ".runtime"
RUNTIME_PYTHON_DIR = RUNTIME_DIR / "python"
RUNTIME_NLTK_DATA = RUNTIME_DIR / "nltk_data"


def sha256_file(path: os.PathLike[str] | str, *, block_size: int = 1 << 22) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(block_size), b""):
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stable_digest(text: str, *, domain: str) -> bytes:
    """Return a domain-separated deterministic digest for Unicode text."""
    h = hashlib.sha256()
    h.update(domain.encode("utf-8"))
    h.update(b"\0")
    h.update(text.encode("utf-8"))
    return h.digest()


def stable_int(text: str, *, domain: str) -> int:
    return int.from_bytes(stable_digest(text, domain=domain)[:16], "big")


def canonical_json(obj: Any, *, indented: bool = True) -> str:
    if indented:
        return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


def atomic_write_bytes(path: os.PathLike[str] | str, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmpname = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmpname, path)
    finally:
        if os.path.exists(tmpname):
            os.unlink(tmpname)


def atomic_write_text(path: os.PathLike[str] | str, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def write_json(path: os.PathLike[str] | str, obj: Any) -> None:
    atomic_write_text(path, canonical_json(obj, indented=True))


def load_json(path: os.PathLike[str] | str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def open_zst_text_write(path: os.PathLike[str] | str, *, level: int = 3) -> TextIO:
    """Open a deterministic zstd-compressed UTF-8 text stream."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = open(path, "wb")
    cctx = zstd.ZstdCompressor(level=level, write_checksum=False, write_content_size=True)
    zstream = cctx.stream_writer(raw)
    text = io_text_wrapper(zstream)
    return _ClosingTextIO(text, raw)


def open_zst_text_read(path: os.PathLike[str] | str) -> TextIO:
    raw = open(path, "rb")
    dctx = zstd.ZstdDecompressor()
    zstream = dctx.stream_reader(raw)
    text = io_text_wrapper(zstream)
    return _ClosingTextIO(text, raw)


def io_text_wrapper(stream: Any) -> TextIO:
    import io

    return io.TextIOWrapper(stream, encoding="utf-8", newline="\n", write_through=True)


class _ClosingTextIO:
    """Small wrapper ensuring both the text stream and underlying raw file close."""

    def __init__(self, text: TextIO, raw: Any) -> None:
        self.text = text
        self.raw = raw

    def __enter__(self) -> TextIO:
        return self.text

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.text.close()
        self.raw.close()


def iter_jsonl_zst(path: os.PathLike[str] | str) -> Iterator[dict[str, Any]]:
    with open_zst_text_read(path) as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def write_jsonl_row(f: TextIO, row: dict[str, Any]) -> None:
    f.write(json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n")


def sha256_streaming_update_file(hasher: Any, path: os.PathLike[str] | str) -> None:
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            hasher.update(block)


def file_record(path: os.PathLike[str] | str, *, root: Path | None = None) -> dict[str, Any]:
    p = Path(path)
    rec: dict[str, Any] = {
        "path": str(p if root is None else p.relative_to(root)),
        "bytes": p.stat().st_size,
        "sha256": sha256_file(p),
    }
    return rec


def finite_percentile(sorted_values: list[float], q: float) -> float | None:
    """Nearest-rank percentile on an already sorted finite list, q in [0,100]."""
    if not sorted_values:
        return None
    if q <= 0:
        return sorted_values[0]
    if q >= 100:
        return sorted_values[-1]
    import math

    idx = max(0, min(len(sorted_values) - 1, math.ceil((q / 100.0) * len(sorted_values)) - 1))
    return sorted_values[idx]


def summarize_distribution(values: Iterable[float]) -> dict[str, Any]:
    vals = sorted(float(v) for v in values)
    if not vals:
        return {"count": 0}
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)
    return {
        "count": len(vals),
        "min": vals[0],
        "p50": finite_percentile(vals, 50),
        "p90": finite_percentile(vals, 90),
        "p95": finite_percentile(vals, 95),
        "p99": finite_percentile(vals, 99),
        "max": vals[-1],
        "mean": mean,
        "stddev_population": var ** 0.5,
    }
