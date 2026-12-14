"""Ablation: controlled depth-1000 LEXICAL-ONLY seeding (no embedding seeds) on 500 subset.
Isolates the embedding-seed contribution inside the union at controlled scale."""
import json, time, sys
import numpy as np
import spacy
sys.path.insert(0, '.')
from run_controlled_union import build_graph, graph_edges, load_np_maps, seed_lexical
from run_pilot_union import ppr_csr

DAMPING = 0.5

def main():
    t0 = time.time()
    np_map = load_np_maps()
    print(f'np map: {len(np_map)}', flush=True)
    nlp = spacy.load('en_core_web_sm', disable=['ner', 'lemmatizer', 'textcat'])
    import pyarrow.parquet as pq
    queries = {str(r['_id']): r['text'] for r in pq.read_table('../benchmark/benchmark-out/hotpotqa/queries/dev.parquet').to_pylist()}
    # use the BACKUP subset pool file (full swap happened for cohort run)
    import os
    poolfile = 'control-pool-500.jsonl.bak' if os.path.exists('control-pool-500.jsonl.bak') else 'control-pool-500.jsonl'
    pools = {}
    for line in open(poolfile):
        d = json.loads(line)
        pools.setdefault(d['query_id'], []).append((d['control_rank'], str(d['doc_id']), d['fused_score']))
    for q in pools: pools[q].sort()
    qids = sorted(pools)[:500]
    comp = open('lexonly500-components.jsonl', 'w')
    for qi, q in enumerate(qids):
        rows = pools[q]
        pool_docs = [d for _, d, _ in rows]
        adj, df = build_graph(pool_docs, np_map)
        nodes, edges = graph_edges(adj)
        qt = queries.get(q, '').lower()
        seed_mass = seed_lexical(qt, adj, df, nlp)
        masses = ppr_csr(nodes, edges, seed_mass, damping=DAMPING) if seed_mass else {}
        fs = np.array([s for _, _, s in rows], dtype=float)
        def minmax(v):
            lo, hi = v.min(), v.max()
            return (v - lo) / (hi - lo) if hi > lo else v * 0
        fn = minmax(fs)
        pm = np.array([masses.get(('p', d), 0.0) for _, d, _ in rows]) if masses else np.zeros(len(rows))
        pn = minmax(pm)
        for i in range(len(rows)):
            comp.write(json.dumps({'query_id': q, 'doc_id': rows[i][1], 'fused_norm': float(fn[i]), 'ppr_norm': float(pn[i])}) + '\n')
        if (qi + 1) % 100 == 0:
            print(f'{qi+1}/500 elapsed {time.time()-t0:.0f}s', flush=True)
    comp.close()
    rows2 = {}
    for line in open('lexonly500-components.jsonl'):
        d = json.loads(line)
        rows2.setdefault(d['query_id'], []).append((d['doc_id'], d['fused_norm'], d['ppr_norm']))
    for a in [0.75]:
        with open(f'lexonly500-sweep-a{a}.jsonl', 'w') as f:
            for q in sorted(rows2):
                scored = [(doc, round(a*fn + (1-a)*pn, 9)) for doc, fn, pn in rows2[q]]
                scored.sort(key=lambda x: (-x[1], x[0]))
                for rank, (doc, s) in enumerate(scored[:100], 1):
                    f.write(json.dumps({'query_id': q, 'rank': rank, 'doc_id': doc, 'score': s}) + '\n')
    print('lexonly ablation written, elapsed', round(time.time()-t0, 1), flush=True)

if __name__ == '__main__':
    main()
