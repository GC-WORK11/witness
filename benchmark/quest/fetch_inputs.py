#!/usr/bin/env python3
"""Fetch and hash-pin public QUEST train/dev corpus inputs.

The sealed test split is deliberately not downloaded by this harness. Existing files
are reused only when their SHA256 matches the pin; downloads are atomic.
"""
import argparse
import hashlib
import json
import os
import urllib.request
import zipfile
from pathlib import Path

PINS = {
    'documents.zip': {
        'url': 'https://storage.googleapis.com/gresearch/quest/documents.zip',
        'sha256': 'e9f14fdf9398a0270468c0b8761c0a56a05ccde639c685c2c39e2a3e5ffb910f',
    },
    'train.jsonl': {
        'url': 'https://storage.googleapis.com/gresearch/quest/train.jsonl',
        'sha256': '45143cc66b378426eef60f7f22765f4d21c10cd9ccd13f6adac6447f06fdbdca',
    },
    'val.jsonl': {
        'url': 'https://storage.googleapis.com/gresearch/quest/val.jsonl',
        'sha256': '7d23798af2d85460941743b1c4ab35a2edeafa7bb3e92479398e8d5f88a44da1',
    },
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 22), b''):
            h.update(chunk)
    return h.hexdigest()


def fetch_one(name, spec, out_dir):
    path = out_dir / name
    if path.exists() and sha256(path) == spec['sha256']:
        return {'name': name, 'path': str(path), 'sha256': spec['sha256'], 'reused': True}
    tmp = path.with_suffix(path.suffix + '.tmp')
    if tmp.exists():
        tmp.unlink()
    with urllib.request.urlopen(spec['url'], timeout=60) as r, open(tmp, 'wb') as w:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            w.write(chunk)
    got = sha256(tmp)
    if got != spec['sha256']:
        tmp.unlink()
        raise RuntimeError(f'{name} SHA256 mismatch: got {got}, expected {spec["sha256"]}')
    os.replace(tmp, path)
    return {'name': name, 'path': str(path), 'sha256': got, 'reused': False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out-dir', default='data/quest')
    ap.add_argument('--manifest', default=None)
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [fetch_one(name, spec, out_dir) for name, spec in PINS.items()]
    docs = out_dir / 'documents.zip'
    with zipfile.ZipFile(docs) as z:
        names = set(z.namelist())
    if 'tmp/documents.jsonl' not in names:
        raise RuntimeError('documents.zip lacks tmp/documents.jsonl')
    result = {
        'schema_version': 'quest-public-input-pins-v1',
        'inputs': rows,
        'test_downloaded': False,
        'test_policy': 'sealed; not fetched by this target',
        'documents_member': 'tmp/documents.jsonl',
    }
    manifest = Path(args.manifest) if args.manifest else out_dir / 'input-manifest.json'
    manifest.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
