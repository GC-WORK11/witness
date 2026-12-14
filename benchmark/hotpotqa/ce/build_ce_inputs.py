#!/usr/bin/env python3
"""Build the CE rerank inputs from the standard pinned acquisition.

Reads the acquired corpus parquet shards and writes corpus-lowered.pkl in the
exact shape rerank_arm.py consumes: {str(_id): title.lower() + ' ' + text.lower()}.
The transform is the documented canonical lowering from HOTPOTQA_REPRODUCE.md.
"""
import argparse, pickle, glob, os
import pyarrow.parquet as pq

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='benchmark/benchmark-out/hotpotqa',
                    help='acquisition output dir containing corpus/0000.parquet..0005.parquet')
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    out = a.out or os.path.join(a.base, 'corpus-lowered.pkl')
    corpus = {}
    for shard in sorted(glob.glob(os.path.join(a.base, 'corpus', '*.parquet'))):
        for r in pq.read_table(shard).to_pylist():
            corpus[str(r['_id'])] = r['title'].lower() + ' ' + r['text'].lower()
        print(f'{shard}: cumulative {len(corpus)}', flush=True)
    assert len(corpus) == 5233329, f'corpus rows {len(corpus)} != 5233329'
    with open(out, 'wb') as f:
        pickle.dump(corpus, f)
    print('wrote', out, len(corpus), 'rows')

if __name__ == '__main__':
    main()
