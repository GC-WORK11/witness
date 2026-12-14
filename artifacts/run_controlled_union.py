"""CONTROLLED union-seeded PPR experiment on the chain's exact depth-1000 fused pool.

Controlled design: candidate universe = chain frozen true-control-pool (dense+BM25 normsum
alpha075 depth-1000, exact bytes sha eb2cd322...). Arms compared on identical pools:
  graphoff = control pool truncated first-100 (exactly the chain frozen graphoff)
  graphon  = chain frozen graphon (augment_v5 coverage-bridge substitution)
  union    = fused_score channel + union-seeded PPR reweighting, same alpha 0.75, same truncation
The ONLY delta vs graphoff is the union-PPR intervention; the only delta vs graphon is mechanism.
No qrels in generation. Test split sealed.
"""
import json, time, sys
import numpy as np
import spacy
import torch
import scipy.sparse as sp
from transformers import AutoTokenizer, AutoModel
from nputil import norm_np
sys.path.insert(0, '.')
from run_pilot_union import ppr_csr, mean_pool, embed

DAMPING = 0.5
SEED_TOPK = 20
SEED_MIN_SIM = 0.3
NQ = int(sys.argv[1]) if len(sys.argv) > 1 else 500
OUTPREFIX = sys.argv[2] if len(sys.argv) > 2 else 'ctrlunion500'


_PHE_CACHE = {}
def embed_phrases_cached(phrases, tok, model, dev):
    missing = [p for p in phrases if p not in _PHE_CACHE]
    if missing:
        vecs = embed(missing, tok, model, dev)
        for p, v in zip(missing, vecs):
            _PHE_CACHE[p] = v
    return np.stack([_PHE_CACHE[p] for p in phrases])

def load_np_maps():
    np_map = {}
    for line in open('np-passages.jsonl'):
        d = json.loads(line)
        np_map[d['id']] = d['nps']
    import os
    if os.path.exists('np-passages-d1000supp.jsonl'):
        for line in open('np-passages-d1000supp.jsonl'):
            d = json.loads(line)
            np_map[d['id']] = d['nps']
    return np_map

def build_graph(pool_docs, np_map):
    adj = {}
    df = {}
    def add(a, b, w):
        adj.setdefault(a, []).append((b, w))
        adj.setdefault(b, []).append((a, w))
    for doc in pool_docs:
        pn = ('p', doc)
        adj.setdefault(pn, [])
        for npv in np_map.get(doc, ()):
            en = ('e', npv)
            add(pn, en, 1.0)
            df[npv] = df.get(npv, 0) + 1
    return adj, df

def graph_edges(adj):
    nodes = sorted(adj.keys())
    edges = []
    seen = set()
    for a, nbrs in adj.items():
        for b, w in nbrs:
            if (a, b) in seen: continue
            seen.add((a, b)); seen.add((b, a))
            edges.append((a, b, w))
    return nodes, edges

def seed_lexical(qt, adj, df, nlp):
    doc = nlp(qt)
    qnps = sorted({norm_np(c.text) for c in doc.noun_chunks if len(norm_np(c.text)) >= 2})
    exact = [n for n in qnps if ('e', n) in adj]
    seeds = exact
    if not seeds:
        qtokens = set()
        for n in qnps: qtokens.update(n.split())
        seeds = [node[1] for node in adj if node[0] == 'e' and qtokens & set(node[1].split())]
    mass = {}
    for n in seeds:
        node = ('e', n)
        mass[node] = mass.get(node, 0) + 1.0 / max(df.get(n, 1), 1)
    return mass

def main():
    t0 = time.time()
    np_map = load_np_maps()
    print(f'np map: {len(np_map)} passages', flush=True)
    dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    tok = AutoTokenizer.from_pretrained('BAAI/bge-small-en-v1.5')
    model = AutoModel.from_pretrained('BAAI/bge-small-en-v1.5').eval().to(dev)
    nlp = spacy.load('en_core_web_sm', disable=['ner', 'lemmatizer', 'textcat'])

    import pyarrow.parquet as pq
    queries = {str(r['_id']): r['text'] for r in pq.read_table('../benchmark/benchmark-out/hotpotqa/queries/dev.parquet').to_pylist()}

    pools = {}
    for line in open('control-pool-500.jsonl'):
        d = json.loads(line)
        pools.setdefault(d['query_id'], []).append((d['control_rank'], str(d['doc_id']), d['fused_score']))
    for q in pools:
        pools[q].sort()
    qids = sorted(pools)[:NQ]
    print(f'{len(qids)} queries, pool depth {len(pools[qids[0]])}', flush=True)

    # coverage stat
    alldocs = set()
    for q in qids:
        alldocs.update(d for _, d, _ in pools[q])
    covd = sum(1 for d in alldocs if d in np_map)
    print(f'np coverage: {covd}/{len(alldocs)} = {covd/len(alldocs)*100:.1f}%', flush=True)

    comp = open(f'{OUTPREFIX}-components.jsonl', 'w')
    stats = {'both': 0, 'lex-only': 0, 'emb-only': 0, 'neither': 0}
    for qi, q in enumerate(qids):
        rows = pools[q]
        pool_docs = [d for _, d, _ in rows]
        adj, df = build_graph(pool_docs, np_map)
        nodes, edges = graph_edges(adj)
        qt = queries.get(q, '').lower()
        lex_mass = seed_lexical(qt, adj, df, nlp)
        # embedding seeds
        phrases = sorted({nn for d2 in pool_docs for nn in np_map.get(d2, ())})
        emb_mass = {}
        if phrases:
            qv = embed([qt], tok, model, dev)[0]
            pv = embed_phrases_cached(phrases, tok, model, dev)
            sims = pv @ qv
            order = np.argsort(-sims)[:SEED_TOPK]
            for i in order:
                if sims[i] < SEED_MIN_SIM: break
                nn = phrases[i]
                emb_mass[('e', nn)] = emb_mass.get(('e', nn), 0) + float(sims[i]) / max(df.get(nn, 1), 1)
        seed_mass = {}
        ls = sum(lex_mass.values()); es = sum(emb_mass.values())
        if ls > 0 and es > 0: stats['both'] += 1
        elif ls > 0: stats['lex-only'] += 1
        elif es > 0: stats['emb-only'] += 1
        else: stats['neither'] += 1
        if ls > 0:
            for k, v in lex_mass.items(): seed_mass[k] = seed_mass.get(k, 0) + 0.5 * v / ls
        if es > 0:
            for k, v in emb_mass.items(): seed_mass[k] = seed_mass.get(k, 0) + 0.5 * v / es
        masses = ppr_csr(nodes, edges, seed_mass, damping=DAMPING) if seed_mass else {}
        fs = np.array([s for _, _, s in rows], dtype=float)
        def minmax(v):
            lo, hi = v.min(), v.max()
            return (v - lo) / (hi - lo) if hi > lo else v * 0
        fn = minmax(fs)
        pm = np.array([masses.get(('p', d), 0.0) for _, d, _ in rows]) if masses else np.zeros(len(rows))
        pn = minmax(pm)
        for i in range(len(rows)):
            comp.write(json.dumps({'query_id': q, 'doc_id': rows[i][1], 'fused_norm': float(fn[i]), 'ppr_norm': float(pn[i]), 'control_rank': rows[i][0]}) + '\n')
        if (qi + 1) % 50 == 0:
            print(f'{qi+1}/{len(qids)} elapsed {time.time()-t0:.0f}s', flush=True)
    comp.close()
    print('wrote components', stats, 'elapsed', round(time.time()-t0, 1), flush=True)

    # sweeps: fused score = alpha*fused_norm + (1-alpha)*ppr_norm over full depth-1000, truncate to top100
    rows2 = {}
    for line in open(f'{OUTPREFIX}-components.jsonl'):
        d = json.loads(line)
        rows2.setdefault(d['query_id'], []).append((d['doc_id'], d['fused_norm'], d['ppr_norm']))
    for a in [0.5, 0.75, 0.9]:
        with open(f'{OUTPREFIX}-sweep-a{a}.jsonl', 'w') as f:
            for q in sorted(rows2):
                scored = [(doc, round(a*fn + (1-a)*pn, 9)) for doc, fn, pn in rows2[q]]
                scored.sort(key=lambda x: (-x[1], x[0]))
                for rank, (doc, s) in enumerate(scored[:100], 1):
                    f.write(json.dumps({'query_id': q, 'rank': rank, 'doc_id': doc, 'score': s}) + '\n')
    print('sweeps written (depth-1000 fused, truncated to top100)', flush=True)

if __name__ == '__main__':
    main()
