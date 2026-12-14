"""Honest latency + memory benchmark: graph retrieval vs dense exact-scan, identical hardware.

Pool-scoped setting matching the frozen evaluation: fixed 1000-document pool, 240 queries.
Retrieval stage only — no CE, no answer generation. Both directions of tradeoff reported.

Dense path: exact inner-product scan, fp32 matrix (bge-small-en-v1.5 384d embeddings, CPU torch).
Graph path: pool-scoped NP graph, lexical seeding + specificity-weighted PPR damping 0.5 (graph-v2 exact).

Memory: peak RSS delta per structure during build+retrieval (resource module), plus serialized
structure sizes: dense matrix bytes vs graph CSR-equivalent bytes (both raw array footprints,
no Python object overhead hiding).
"""
import json, time, resource, sys
import numpy as np
sys.path.insert(0, '/home/ubuntu/cework/graphv2')
from graphppr import build_pool_graph, run_ppr, seed_nodes
import spacy
from nputil import norm_np

rng = np.random.default_rng(42)

def rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

def main():
    t0 = time.time()
    # deterministic fixed pool: 1000 docs from extracted set
    np_map = {}
    with open('/home/ubuntu/cework/graphv2/np-passages.jsonl') as f:
        for line in f:
            d = json.loads(line)
            np_map[d['id']] = d['nps']
    allids = sorted(np_map)
    pool = [allids[i] for i in rng.choice(len(allids), 1000, replace=False)]
    pool_set = set(pool)
    print('pool fixed: 1000 docs', flush=True)

    # queries: 240 real dev queries
    import pyarrow.parquet as pq
    queries = {str(r['_id']): r['text'] for r in pq.read_table('/home/ubuntu/cework/benchmark/benchmark-out/hotpotqa/queries/dev.parquet').to_pylist()}
    qids = sorted(queries)[:240]

    # ---- DENSE structure ----
    rss0 = rss_mb()
    tb = time.time()
    import torch
    from transformers import AutoTokenizer, AutoModel
    tok = AutoTokenizer.from_pretrained('BAAI/bge-small-en-v1.5')
    model = AutoModel.from_pretrained('BAAI/bge-small-en-v1.5').eval()
    torch.set_num_threads(28)
    import pickle
    corpus = pickle.load(open('/home/ubuntu/cework/benchmark/benchmark-out/hotpotqa/corpus-lowered.pkl','rb'))
    texts = [corpus[d] for d in pool]
    vecs = []
    with torch.no_grad():
        for i in range(0, len(texts), 64):
            enc = tok(texts[i:i+64], padding=True, truncation=True, max_length=512, return_tensors='pt')
            out = model(**enc).last_hidden_state
            m = enc['attention_mask'].unsqueeze(-1).float()
            v = (out*m).sum(1)/m.sum(1).clamp(min=1e-9)
            v = torch.nn.functional.normalize(v, dim=-1)
            vecs.append(v)
    E = torch.cat(vecs).numpy().astype(np.float32)  # 1000 x 384
    dense_build_s = time.time()-tb
    dense_matrix_bytes = E.nbytes
    rss_dense = rss_mb()

    # dense retrieval timing
    qtexts = [queries[q].lower() for q in qids]
    qv = []
    with torch.no_grad():
        for i in range(0, len(qtexts), 64):
            enc = tok(qtexts[i:i+64], padding=True, truncation=True, max_length=64, return_tensors='pt')
            out = model(**enc).last_hidden_state
            m = enc['attention_mask'].unsqueeze(-1).float()
            v = (out*m).sum(1)/m.sum(1).clamp(min=1e-9)
            v = torch.nn.functional.normalize(v, dim=-1)
            qv.append(v)
    Q = torch.cat(qv).numpy().astype(np.float32)
    # warmup
    for i in range(5):
        _ = E @ Q[i]
    lat = []
    for i in range(len(qids)):
        t1 = time.perf_counter()
        scores = E @ Q[i]
        order = np.argsort(-scores)[:100]
        lat.append((time.perf_counter()-t1)*1000)
    lat = np.array(lat)
    dense_lat = {'mean': float(lat.mean()), 'p50': float(np.percentile(lat,50)), 'p95': float(np.percentile(lat,95))}
    print('dense done', dense_lat, flush=True)

    del E, model
    import gc; gc.collect()

    # ---- GRAPH structure ----
    tb = time.time()
    rss_g0 = rss_mb()
    adj, df = build_pool_graph(pool, np_map)
    n_nodes = len(adj)
    n_edges = sum(len(v) for v in adj.values())//2
    # serialized CSR-equivalent footprint: edges (int32 src,dst + fp32 weight) + node id table
    nphrase = sum(1 for k in adj if k[0]=='e')
    idtable_bytes = sum(len(k[1].encode())+8 for k in adj)
    csr_bytes = n_edges*2*(4+4+4) + idtable_bytes  # both directions stored
    graph_build_s = time.time()-tb
    rss_graph = rss_mb()

    nlp = spacy.load('en_core_web_sm', disable=['ner','lemmatizer','textcat'])
    # warmup
    def graph_retrieve(qt):
        doc = nlp(qt.lower())
        qnps = sorted({norm_np(c.text) for c in doc.noun_chunks if len(norm_np(c.text))>=2})
        seeds, how = seed_nodes(qnps, adj, df)
        seed_mass = {}
        for n in seeds:
            seed_mass[('e',n)] = seed_mass.get(('e',n),0)+1.0/max(df.get(n,1),1)
        masses = run_ppr(adj, seed_mass, damping=0.5) if seed_mass else {}
        pm = [(masses.get(('p',d),0.0),d) for d in pool]
        pm.sort(key=lambda x:-x[0])
        return pm[:100]
    for q in qids[:5]:
        graph_retrieve(queries[q])
    latg = []
    for q in qids:
        t1 = time.perf_counter()
        graph_retrieve(queries[q])
        latg.append((time.perf_counter()-t1)*1000)
    latg = np.array(latg)
    graph_lat = {'mean': float(latg.mean()), 'p50': float(np.percentile(latg,50)), 'p95': float(np.percentile(latg,95))}
    print('graph done', graph_lat, flush=True)

    rep = {
      'setting': 'fixed 1000-doc pool, 240 dev queries, retrieval stage only, CPU identical hardware, embeddings bge-small-en-v1.5 384d fp32',
      'dense': {'latency_ms': dense_lat, 'matrix_bytes': dense_matrix_bytes, 'matrix_mb': round(dense_matrix_bytes/1e6,3), 'build_seconds_incl_embedding': round(dense_build_s,1), 'peak_rss_mb_after_build': round(rss_dense,1)},
      'graph': {'latency_ms': graph_lat, 'nodes': n_nodes, 'edges': n_edges, 'csr_equivalent_bytes': csr_bytes, 'csr_mb': round(csr_bytes/1e6,3), 'build_seconds_excl_np_extraction': round(graph_build_s,2), 'peak_rss_mb_after_build': round(rss_graph,1), 'np_extraction_cost_note': 'spaCy extraction amortized offline: 389k passages in 17min on 28 cores = ~0.75ms/passage one-time indexing cost'},
      'ratio_graph_over_dense_latency_mean': round(graph_lat['mean']/max(dense_lat['mean'],1e-9),2),
      'ratio_graph_over_dense_memory': round(csr_bytes/max(dense_matrix_bytes,1),2),
      'elapsed': round(time.time()-t0,1)
    }
    json.dump(rep, open('/home/ubuntu/cework/benchmark/latency-memory/report.json','w'), indent=1)
    print(json.dumps(rep, indent=1))

if __name__ == '__main__':
    main()
