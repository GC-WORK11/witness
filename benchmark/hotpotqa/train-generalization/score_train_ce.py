#!/usr/bin/env python3
"""Score train-cohort CE cascade artifacts with the same validated scorer as dev.

Repo-relative outsider path: materializes the two shipped .jsonl.gz artifacts into
benchmark/benchmark-out, requires qrels built by build_train2000_qrels.py, and writes
train-ce-analysis.json there.
"""
import gzip, json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
OUT = ROOT / 'benchmark' / 'benchmark-out' / 'hotpotqa' / 'train-generalization'
SCORER = ROOT / 'benchmark' / 'hotpotqa' / 'score_pytrec.py'
QRELS = Path(os.environ.get('TRAIN2000_QRELS', HERE / 'qrels-train2000.parquet'))


def materialize(name):
    src = HERE / f'{name}.gz'
    dst = OUT / name
    OUT.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        raise SystemExit(f'missing frozen artifact {src}')
    with gzip.open(src, 'rb') as fin, open(dst, 'wb') as fout:
        while True:
            block = fin.read(1 << 22)
            if not block:
                break
            fout.write(block)
    return dst


def score(path):
    r = subprocess.run([sys.executable, str(SCORER), '--qrels', str(QRELS), '--ranking', str(path), '--expect-k', '100'],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return {'error': (r.stderr or r.stdout)[-300:]}
    d = json.loads(r.stdout[r.stdout.index('{'):])
    return d['means']


def main():
    if not QRELS.exists():
        raise SystemExit(f'missing {QRELS}; run build_train2000_qrels.py first')
    dense_base = materialize('dense-train2000.topk.jsonl')
    ce_out = materialize('dense-train2000-ce.jsonl')
    out = {}
    for name, path in (('train dense-only', dense_base), ('train dense + CE', ce_out)):
        out[name] = score(path)
    rendered = json.dumps(out, indent=1)
    print(rendered)
    OUT.mkdir(parents=True, exist_ok=True)
    generated = rendered
    with open(OUT / 'train-ce-analysis.json', 'w') as f:
        f.write(generated)
    frozen = (HERE / 'train-ce-analysis.json').read_text()
    if generated != frozen:
        raise SystemExit('recomputed train CE analysis does not byte-match frozen train-ce-analysis.json')


if __name__ == '__main__':
    main()
