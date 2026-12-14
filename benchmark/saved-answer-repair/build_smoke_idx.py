#!/usr/bin/env python3
"""Build the document-index slice needed by the saved-answer smoke batches."""
import argparse
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutations', required=True)
    ap.add_argument('--batches', type=int, default=1)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    selected = set()
    batches = 0
    with open(args.mutations, encoding='utf-8') as f:
        for line in f:
            row = json.loads(line)
            if row['batch_id'] >= args.batches:
                continue
            batches += 1
            for op in row['ops']:
                selected.add(op['idx'])
    if batches != args.batches:
        raise SystemExit(f'expected {args.batches} mutation batches, found {batches}')
    out = sorted(selected)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as w:
        json.dump(out, w, separators=(',', ':'))
        w.write('\n')
    print(json.dumps({'out': args.out, 'batches': batches, 'docs': len(out), 'idx': out}, sort_keys=True))


if __name__ == '__main__':
    main()
