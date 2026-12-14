"""Canonical full-cohort LEXICAL-ONLY controlled arm — CPU-only, no GPU anywhere in retrieval.
Same frozen depth-1000 pools, alpha sweep, truncation to top100. 5447 dev queries."""
import json, time, sys
import numpy as np
import spacy
sys.path.insert(0, '.')
from run_controlled_union import build_graph, graph_edges, load_np_maps, seed_lexical
from run_pilot_union import ppr_csr
from multiprocessing import Pool

DAMPING = 0.5

_NP = None
_NLP = None
def init_worker():
    global _NP, _NLP
    _NP = load_np_maps()
    _NLP = spacy.load('en_core_web_sm', disable=['ner', 'lemmatizer', 'textcat'])

def process_query(args):
    global _NP, _NLP
    q, rows, qt = args
    np_map = _NP
    pool_docs = [d for _, d, _ in rows]
    adj, df = build_graph(pool_docs, np_map)
    nodes, edges = graph_edges(adj)
    nlp = _NLP
    seed_mass = seed_lexical(qt, adj, df, nlp)
    masses = ppr_csr(nodes, edges, seed_mass, damping=DAMPING) if seed_mass else {}
    fs = np.array([s for _, _, s in rows], dtype=float)
    def minmax(v):
        lo, hi = v.min(), v.max()
        return (v - lo) / (hi - lo) if hi > lo else v * 0
    fn = minmax(fs)
    pm = np.array([masses.get(('p', d), 0.0) for _, d, _ in rows]) if masses else np.zeros(len(rows))
    pn = minmax(pm)
    return q, [(rows[i][1], float(fn[i]), float(pn[i])) for i in range(len(rows))]

def main():
    t0 = time.time()
    import pyarrow.parquet as pq
    queries = {str(r['_id']): r['text'] for r in pq.read_table('../benchmark/benchmark-out/hotpotqa/queries/dev.parquet').to_pylist()}
    pools = {}
    for line in open('control-pool-full-flat.jsonl'):
        d = json.loads(line)
        pools.setdefault(d['query_id'], []).append((d['control_rank'], str(d['doc_id']), d['fused_score']))
    for q in pools: pools[q].sort()
    qids = sorted(pools)
    print(f'{len(qids)} queries full cohort', flush=True)
    tasks = [(q, pools[q], queries.get(q, '').lower()) for q in qids]
    comp = open('lexonlyfull-components.jsonl', 'w')
    done = 0
    with Pool(20, initializer=init_worker) as p:
        for q, rows in p.imap_unordered(process_query, tasks, chunksize=4):
            for doc, fn, pn in rows:
                comp.write(json.dumps({'query_id': q, 'doc_id': doc, 'fused_norm': fn, 'ppr_norm': pn}) + '\n')
            done += 1
            if done % 250 == 0:
                print(f'{done}/{len(qids)} elapsed {time.time()-t0:.0f}s', flush=True)
    comp.close()
    print('components done, building sweeps', flush=True)
    rows2 = {}
    for line in open('lexonlyfull-components.jsonl'):
        d = json.loads(line)
        rows2.setdefault(d['query_id'], []).append((d['doc_id'], d['fused_norm'], d['ppr_norm']))
    for a in [0.5, 0.75, 0.9]:
        with open(f'lexonlyfull-sweep-a{a}.jsonl', 'w') as f:
            for q in sorted(rows2):
                scored = [(doc, round(a*fn + (1-a)*pn, 9)) for doc, fn, pn in rows2[q]]
                scored.sort(key=lambda x: (-x[1], x[0]))
                for rank, (doc, s) in enumerate(scored[:100], 1):
                    f.write(json.dumps({'query_id': q, 'rank': rank, 'doc_id': doc, 'score': s}) + '\n')
    print('LEXONLY FULL COHORT COMPLETE elapsed', round(time.time()-t0, 1), flush=True)

if __name__ == '__main__':
    main()
