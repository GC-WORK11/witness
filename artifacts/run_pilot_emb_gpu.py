"""Graph-v2 pilot v2: EMBEDDING-based seeding (bge-small-en-v1.5, CPU) replacing lexical seeding.
Everything else identical to v1. Tests the literature hypothesis that seeding quality is the binding constraint.
Deviations still documented: no synonymy edges, pool-local df, no typed relations, CPU small embedder (33M vs their 7B)."""
import json, time, sys
import numpy as np
import spacy
import torch
from transformers import AutoTokenizer, AutoModel
from graphppr import build_pool_graph, run_ppr
from nputil import norm_np

ALPHA = 0.75  # fixed from v1 sweep region center — documented, exploratory
DAMPING = 0.5
SEED_TOPK = 20
SEED_MIN_SIM = 0.3

def mean_pool(last_hidden, mask):
    m = mask.unsqueeze(-1).float()
    return (last_hidden * m).sum(1) / m.sum(1).clamp(min=1e-9)

def embed(texts, tok, model, batch=512):
    vecs = []
    with torch.no_grad():
        for i in range(0, len(texts), batch):
            enc = tok(texts[i:i+batch], padding=True, truncation=True, max_length=64, return_tensors='pt').to('cuda')
            out = model(**enc).last_hidden_state
            v = mean_pool(out, enc['attention_mask'])
            v = torch.nn.functional.normalize(v, dim=-1)
            vecs.append(v.cpu())
    return torch.cat(vecs).numpy()

def main():
    t0 = time.time()
    np_map = {}
    for line in open('np-passages.jsonl'):
        d = json.loads(line)
        np_map[d['id']] = d['nps']
    print('np map loaded', flush=True)
    tok = AutoTokenizer.from_pretrained('BAAI/bge-small-en-v1.5')
    model = AutoModel.from_pretrained('BAAI/bge-small-en-v1.5').eval().cuda()
    torch.set_num_threads(24)

    import pyarrow.parquet as pq
    queries = {str(r['_id']): r['text'] for r in pq.read_table('../benchmark/benchmark-out/hotpotqa/queries/dev.parquet').to_pylist()}
    cands = {}
    with open('../benchmark/evidence/hotpotqa-frozen-rankings-v1/dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl') as f:
        for line in f:
            d = json.loads(line)
            cands.setdefault(d['query_id'], []).append((d['rank'], d['doc_id'], d['score']))
    for q in cands:
        cands[q].sort()

    out = open('graphv2-emb-components.jsonl', 'w')
    nseeded = 0
    for qi, q in enumerate(sorted(cands)):
        rows = cands[q]
        pool_docs = [d for _, d, _ in rows]
        adj, df = build_pool_graph(pool_docs, np_map)
        # collect pool phrase nodes
        phrases = sorted({n for doc in pool_docs for n in np_map.get(doc, ())})
        qt = queries.get(q, '').lower()
        # embedding seeding: embed query + phrases, cosine top-k
        vecs = embed([qt] + phrases, tok, model)
        qv = vecs[0]
        pv = vecs[1:]
        sims = (pv @ qv) if len(phrases) else np.array([])
        order = np.argsort(-sims)[:SEED_TOPK] if len(sims) else []
        seed_mass = {}
        for i in order:
            if sims[i] < SEED_MIN_SIM:
                break
            n = phrases[i]
            seed_mass[('e', n)] = seed_mass.get(('e', n), 0) + float(sims[i]) / max(df.get(n, 1), 1)
        if seed_mass:
            nseeded += 1
        masses = run_ppr(adj, seed_mass, damping=DAMPING) if seed_mass else {}
        dense_scores = np.array([s for _, _, s in rows], dtype=float)
        def minmax(v):
            lo, hi = v.min(), v.max()
            return (v - lo) / (hi - lo) if hi > lo else v * 0
        dn = minmax(dense_scores)
        pm = np.array([masses.get(('p', d), 0.0) for _, d, _ in rows]) if masses else np.zeros(len(rows))
        pn = minmax(pm)
        for i in range(len(rows)):
            out.write(json.dumps({'query_id': q, 'doc_id': rows[i][1], 'dense_norm': float(dn[i]), 'ppr_norm': float(pn[i])}) + '\n')
        if (qi + 1) % 500 == 0:
            print(f'{qi+1}/{len(cands)} elapsed {time.time()-t0:.0f}s', flush=True)
    out.close()
    print('wrote graphv2-emb-components.jsonl seeded', nseeded, 'elapsed', round(time.time()-t0, 1), flush=True)

if __name__ == '__main__':
    main()
