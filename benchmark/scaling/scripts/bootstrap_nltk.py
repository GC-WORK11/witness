#!/usr/bin/env python3
"""Bootstrap the exact public NLTK/tagging dependency used by this harness.

Everything is written below benchmark/scaling/.runtime (or an explicitly supplied
runtime root), never into the SDK and never into benchmark shared state. The
wheel and tagger zip are hash-pinned. Runtime dependency files are caches, not
measurement artifacts; this manifest is the artifact recording their provenance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

from scalinglib import (
    RUNTIME_DIR,
    RUNTIME_NLTK_DATA,
    RUNTIME_PYTHON_DIR,
    SCALING_ROOT,
    atomic_write_bytes,
    sha256_file,
    write_json,
)

NLTK_VERSION = "3.10.4"
NLTK_WHEEL_SHA256 = "769ba5413f265b7d3e87cd163cc28efa01e29eeef8bb6080bc907949d9fcfb51"
TAGGER_URL = "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/taggers/averaged_perceptron_tagger_eng.zip"
TAGGER_SHA256 = "6025f530624335c67d6547d44757b357b4e79bae030a0383e9887a92c1718f0b"
TAGGER_BYTES = 1539115
PYPI_JSON = f"https://pypi.org/pypi/nltk/{NLTK_VERSION}/json"


def download(url: str, dest: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmpname = tempfile.mkstemp(prefix=dest.name + ".", suffix=".tmp", dir=dest.parent)
    os.close(fd)
    try:
        with urllib.request.urlopen(url, timeout=120) as response, open(tmpname, "wb") as out:
            shutil.copyfileobj(response, out, length=1 << 20)
        os.replace(tmpname, dest)
    finally:
        if os.path.exists(tmpname):
            os.unlink(tmpname)
    return sha256_file(dest)


def ensure_nltk_wheel(runtime: Path, downloads: Path) -> dict:
    wheel = downloads / f"nltk-{NLTK_VERSION}-py3-none-any.whl"
    if wheel.exists() and sha256_file(wheel) == NLTK_WHEEL_SHA256:
        action = "reused_exact"
        url = PYPI_JSON
    else:
        with urllib.request.urlopen(PYPI_JSON, timeout=30) as response:
            meta = json.load(response)
        wheel_meta = next(x for x in meta["urls"] if x["packagetype"] == "bdist_wheel")
        url = wheel_meta["url"]
        got = download(url, wheel)
        if got != NLTK_WHEEL_SHA256:
            raise RuntimeError(f"nltk wheel sha256 mismatch: expected {NLTK_WHEEL_SHA256}, got {got}")
        action = "downloaded_atomic"
    target = runtime / "python"
    target.mkdir(parents=True, exist_ok=True)
    # pip install is exact because it installs the already hash-verified local wheel.
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-deps",
        "--no-index",
        "--disable-pip-version-check",
        "--target",
        str(target),
        str(wheel),
    ]
    proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        raise RuntimeError("pip install of pinned NLTK wheel failed:\n" + proc.stdout[-4000:])
    return {
        "package": "nltk",
        "version": NLTK_VERSION,
        "wheel": wheel.name,
        "url": url,
        "sha256": NLTK_WHEEL_SHA256,
        "action": action,
        "install_target": str(target),
    }


def safe_extract_tagger(zip_path: Path, nltk_data: Path) -> None:
    taggers = nltk_data / "taggers"
    tmp_parent = nltk_data / ".extract-tmp"
    if tmp_parent.exists():
        shutil.rmtree(tmp_parent)
    tmp_parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename
            if name.startswith("/") or ".." in Path(name).parts:
                raise RuntimeError(f"unsafe zip member {name!r}")
            zf.extract(info, tmp_parent)
    # The archive normally contains one top-level averaged_perceptron_tagger_eng directory.
    candidates = [p for p in tmp_parent.iterdir() if p.is_dir() and p.name == "averaged_perceptron_tagger_eng"]
    if not candidates:
        candidates = [tmp_parent]
    src = candidates[0] / "averaged_perceptron_tagger_eng" if (candidates[0] / "averaged_perceptron_tagger_eng").is_dir() else candidates[0]
    if src.name != "averaged_perceptron_tagger_eng":
        src = candidates[0]
    if src.name != "averaged_perceptron_tagger_eng":
        raise RuntimeError(f"could not locate averaged_perceptron_tagger_eng in {zip_path}")
    taggers.mkdir(parents=True, exist_ok=True)
    dst = taggers / "averaged_perceptron_tagger_eng"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.move(str(src), str(dst))
    shutil.rmtree(tmp_parent)
    required = [
        "averaged_perceptron_tagger_eng.weights.json",
        "averaged_perceptron_tagger_eng.classes.json",
        "averaged_perceptron_tagger_eng.tagdict.json",
    ]
    missing = [name for name in required if not (dst / name).exists()]
    if missing:
        raise RuntimeError("tagger extraction missing required files: " + ", ".join(missing))


def ensure_tagger(runtime: Path, downloads: Path) -> dict:
    zip_path = downloads / "averaged_perceptron_tagger_eng.zip"
    if zip_path.exists() and sha256_file(zip_path) == TAGGER_SHA256:
        action = "reused_exact"
    else:
        got = download(TAGGER_URL, zip_path)
        if got != TAGGER_SHA256:
            raise RuntimeError(f"tagger zip sha256 mismatch: expected {TAGGER_SHA256}, got {got}")
        action = "downloaded_atomic"
    if zip_path.stat().st_size != TAGGER_BYTES:
        raise RuntimeError(f"tagger zip byte count mismatch: expected {TAGGER_BYTES}, got {zip_path.stat().st_size}")
    nltk_data = runtime / "nltk_data"
    extracted = nltk_data / "taggers" / "averaged_perceptron_tagger_eng" / "averaged_perceptron_tagger_eng.weights.json"
    if not extracted.exists():
        safe_extract_tagger(zip_path, nltk_data)
    return {
        "resource": "averaged_perceptron_tagger_eng",
        "url": TAGGER_URL,
        "sha256": TAGGER_SHA256,
        "bytes": TAGGER_BYTES,
        "action": action,
        "nltk_data": str(nltk_data),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime", default=str(RUNTIME_DIR))
    ap.add_argument("--manifest", default=str(SCALING_ROOT / "data" / "results" / "dependency-bootstrap.json"))
    args = ap.parse_args()
    t0 = time.perf_counter()
    runtime = Path(args.runtime)
    downloads = runtime / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    records = [ensure_nltk_wheel(runtime, downloads), ensure_tagger(runtime, downloads)]

    # Import validation uses only the runtime path plus the already installed scientific stack.
    sys.path.insert(0, str(runtime / "python"))
    import nltk

    nltk.data.path.insert(0, str(runtime / "nltk_data"))
    tags = nltk.pos_tag(["Anarchism", "is", "a", "political", "philosophy"])
    if len(tags) != 5 or tags[0][0] != "Anarchism":
        raise RuntimeError(f"NLTK POS validation failed: {tags!r}")
    manifest = {
        "schema_version": "witness-scaling-dependency-bootstrap-v1",
        "ok": True,
        "records": records,
        "nltk_imported_version": nltk.__version__,
        "validation_probe_tags": tags,
        "seconds": time.perf_counter() - t0,
        "notes": [
            "runtime files under .runtime are dependency caches and are not measurement artifacts",
            "the wheel and tagger source bytes are hash-pinned here",
        ],
    }
    write_json(args.manifest, manifest)
    print(json.dumps({"ok": True, "manifest": args.manifest, "nltk_version": nltk.__version__}, sort_keys=True))


if __name__ == "__main__":
    main()
