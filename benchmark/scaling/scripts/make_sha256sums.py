#!/usr/bin/env python3
"""Generate or verify benchmark/scaling/SHA256SUMS.

Every source, configuration, data, result, and log artifact below benchmark/scaling
is hashed except SHA256SUMS itself and disposable runtime/cache directories
(.runtime, __pycache__). Runtime dependencies are not measurement artifacts; their
exact wheel/resource source hashes are pinned in data/results/dependency-bootstrap.json.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from scalinglib import SCALING_ROOT, atomic_write_text, sha256_file

EXCLUDED_DIR_NAMES = {".runtime", "__pycache__"}
SUMS_NAME = "SHA256SUMS"


def artifact_files(root: Path = SCALING_ROOT) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if rel.parts and any(part in EXCLUDED_DIR_NAMES for part in rel.parts[:-1]):
            continue
        if rel.as_posix() == SUMS_NAME:
            continue
        files.append(path)
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def render_sums(root: Path = SCALING_ROOT) -> str:
    lines = []
    for path in artifact_files(root):
        rel = path.relative_to(root).as_posix()
        lines.append(f"{sha256_file(path)}  {rel}\n")
    return "".join(lines)


def verify(root: Path = SCALING_ROOT) -> tuple[bool, list[str]]:
    sums_path = root / SUMS_NAME
    errors: list[str] = []
    entries: dict[str, str] = {}
    if not sums_path.exists():
        return False, ["SHA256SUMS is missing"]
    for lineno, line in enumerate(sums_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            digest, rel = line.split("  ", 1)
        except ValueError:
            errors.append(f"line {lineno}: malformed")
            continue
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            errors.append(f"line {lineno}: malformed sha256")
            continue
        entries[rel] = digest
        path = root / rel
        if not path.exists():
            errors.append(f"{rel}: missing")
            continue
        actual = sha256_file(path)
        if actual != digest:
            errors.append(f"{rel}: sha256 mismatch expected {digest} got {actual}")
    actual_files = {p.relative_to(root).as_posix() for p in artifact_files(root)}
    for rel in sorted(actual_files - set(entries)):
        errors.append(f"{rel}: artifact missing from SHA256SUMS")
    for rel in sorted(set(entries) - actual_files):
        errors.append(f"{rel}: listed path is absent or excluded")
    return not errors, errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--out", default=str(SCALING_ROOT / SUMS_NAME))
    args = ap.parse_args()
    if args.verify:
        ok, errors = verify()
        for error in errors[:50]:
            print(error, file=sys.stderr)
        print(f"verify ok={ok} errors={len(errors)}")
        raise SystemExit(0 if ok else 2)
    text = render_sums()
    atomic_write_text(args.out, text)
    count = len(text.splitlines())
    print(f"wrote {args.out} entries={count}")


if __name__ == "__main__":
    main()
