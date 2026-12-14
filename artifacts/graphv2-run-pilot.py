"""Graph-v2 pilot measurement: pool-scoped NP graph PPR fused with dense, HotpotQA dev.

Honest deviations from HippoRAG published design, all documented:
 1. NO LLM OpenIE — spaCy noun_chunks instead of LLM triples; no typed relations; co-occurrence via passage nodes only
 2. NO synonymy edges in v1 (GPU-dependent; will follow)
 3. Pool-local df for specificity (pools of 100/query) not corpus-global
 4. Query seeding by exact normalized NP match, token-overlap fallback — not embedding similarity (CPU-only v1)
 5. alpha=0.5 fixed a priori, untuned — first measurement only
"""
import json, pickle, sys, time
import numpy as np
import spacy
from graphppr import build_pool_graph, run_ppr, seed_nodes
from nputil import norm_np

ALPHA = 0.5
DAMPING = 0.5

def main():
    t0 = time.time()
    np_map = {}
    for line in open('np-passages.jsonl'):
        d = json.loads(line)
        np_map[d['id']] = d['nps']
    print(f'np map: {len(np_map)} passages', flush=True)
    nlp = spacy.load('en_core_web_sm', disable=['ner', 'lemmatizer', 'textcat'])

    import pyarrow.parquet as pq
    queries = {str(r['_id']): r['text'] for r in pq.read_table('../benchmark/benchmark-out/hotpotqa/queries/dev.parquet').to_pylist()}

    cands = {}
    with open('../benchmark/evidence/hotpotqa-frozen-rankings-v1/dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl') as f:
        for line in f:
            d = json.loads(line)
            cands.setdefault(d['query_id'], []).append((d['rank'], d['doc_id'], d['score']))
    for q in cands:
        cands[q].sort()

    out = open('graphv2-fused.jsonl', 'w')
    stats = {'exact': 0, 'token-overlap': 0, 'empty': 0}
    for qi, q in enumerate(sorted(cands)):
        qt = queries.get(q, '').lower()
        doc = nlp(qt)
        qnps = sorted({norm_np(c.text) for c in doc.noun_chunks if len(norm_np(c.text)) >= 2})
        rows = cands[q]
        pool_docs = [d for _, d, _ in rows]
        adj, df = build_pool_graph(pool_docs, np_map)
        seeds, how = seed_nodes(qnps, adj, df)
        stats[how if seeds else 'empty'] = stats.get(how if seeds else 'empty', 0) + 1
        seed_mass = {}
        for n in seeds:
            node = ('e', n)
            seed_mass[node] = seed_mass.get(node, 0) + 1.0 / max(df.get(n, 1), 1)
        masses = run_ppr(adj, seed_mass, damping=DAMPING) if seed_mass else {}
        dense_scores = np.array([s for _, _, s in rows], dtype=float)
        def minmax(v):
            lo, hi = v.min(), v.max()
            return (v - lo) / (hi - lo) if hi > lo else v * 0
        dn = minmax(dense_scores)
        pn = np.zeros(len(rows))
        if masses:
            pm = np.array([masses.get(('p', d), 0.0) for _, d, _ in rows])
            pn = minmax(pm)
        fused = ALPHA * dn + (1 - ALPHA) * pn
        order = sorted(range(len(rows)), key=lambda i: (-fused[i], rows[i][1]))
        for rank, i in enumerate(order, 1):
            out.write(json.dumps({'query_id': q, 'rank': rank, 'doc_id': rows[i][1], 'score': float(fused[i])}) + '\n')
        if (qi + 1) % 500 == 0:
            print(f'{qi+1}/{len(cands)} elapsed {time.time()-t0:.0f}s', flush=True)
    out.close()
    print('wrote graphv2-fused.jsonl', stats, 'elapsed', round(time.time()-t0, 1), flush=True)

if __name__ == '__main__':
    main()
