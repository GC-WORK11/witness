"""v2: algorithmic-fair latency — scipy CSR vectorized PPR vs dense scan, plus query-processing-inclusive latency.

v1 measured pure-Python PPR loops (implementation artifact, 895ms/query). v2 measures the ALGORITHM:
PPR as sparse matrix-vector power iteration (scipy CSR), plus honest accounting of what each path
must compute per query:
  dense: query embedding (neural forward pass) + matrix scan
  graph: query NP extraction (spaCy parse) + seed matching + PPR iterations
"""
import json, time, sys
import numpy as np
import scipy.sparse as sp
sys.path.insert(0, '/home/ubuntu/cework/graphv2')
from graphppr import build_pool_graph, seed_nodes
import spacy
from nputil import norm_np

rng = np.random.default_rng(42)

def main():
    t0=time.time()
    np_map = {}
    with open('/home/ubuntu/cework/graphv2/np-passages.jsonl') as f:
        for line in f:
            d = json.loads(line)
            np_map[d['id']] = d['nps']
    allids = sorted(np_map)
    pool = [allids[i] for i in rng.choice(len(allids), 1000, replace=False)]

    import pyarrow.parquet as pq
    queries = {str(r['_id']): r['text'] for r in pq.read_table('/home/ubuntu/cework/benchmark/benchmark-out/hotpotqa/queries/dev.parquet').to_pylist()}
    qids = sorted(queries)[:240]

    # ---- dense structure ----
    import torch
    from transformers import AutoTokenizer, AutoModel
    tok = AutoTokenizer.from_pretrained('BAAI/bge-small-en-v1.5')
    model = AutoModel.from_pretrained('BAAI/bge-small-en-v1.5').eval()
    torch.set_num_threads(28)
    import pickle
    corpus = pickle.load(open('/home/ubuntu/cework/benchmark/benchmark-out/hotpotqa/corpus-lowered.pkl','rb'))
    texts=[corpus[d] for d in pool]
    vecs=[]
    with torch.no_grad():
        for i in range(0,len(texts),64):
            enc=tok(texts[i:i+64],padding=True,truncation=True,max_length=512,return_tensors='pt')
            out=model(**enc).last_hidden_state
            m=enc['attention_mask'].unsqueeze(-1).float()
            v=(out*m).sum(1)/m.sum(1).clamp(min=1e-9)
            v=torch.nn.functional.normalize(v,dim=-1)
            vecs.append(v)
    E=torch.cat(vecs).numpy().astype(np.float32)

    def embed_query(qt):
        with torch.no_grad():
            enc=tok([qt.lower()],padding=True,truncation=True,max_length=64,return_tensors='pt')
            out=model(**enc).last_hidden_state
            m=enc['attention_mask'].unsqueeze(-1).float()
            v=(out*m).sum(1)/m.sum(1).clamp(min=1e-9)
            return torch.nn.functional.normalize(v,dim=-1).numpy().astype(np.float32)[0]

    # dense scan-only latency
    qv0=embed_query(queries[qids[0]])
    for i in range(5): _=E@qv0
    lat_scan=[]
    for q in qids:
        qv=embed_query(queries[q])
        t1=time.perf_counter()
        s=E@qv;o=np.argsort(-s)[:100]
        lat_scan.append((time.perf_counter()-t1)*1000)
    # dense full latency incl query embedding
    lat_full=[]
    for q in qids:
        t1=time.perf_counter()
        qv=embed_query(queries[q])
        s=E@qv;o=np.argsort(-s)[:100]
        lat_full.append((time.perf_counter()-t1)*1000)
    del model,E
    import gc;gc.collect()

    # ---- graph structure, scipy CSR ----
    adj,df=build_pool_graph(pool,np_map)
    nodes=list(adj.keys())
    idx={n:i for i,n in enumerate(nodes)}
    N=len(nodes)
    rows=[];cols=[];vals=[]
    for n in nodes:
        deg=sum(w for _,w in adj[n]) or 1.0
        for m2,w in adj[n]:
            rows.append(idx[m2]);cols.append(idx[n]);vals.append(w/deg)  # column-stochastic: M[dst,src]
    M=sp.csr_matrix((vals,(rows,cols)),shape=(N,N))
    nlp=spacy.load('en_core_web_sm',disable=['ner','lemmatizer','textcat'])

    def graph_retrieve_ppr(qt,damping=0.5,tol=1e-6,maxiter=100):
        doc=nlp(qt.lower())
        qnps=sorted({norm_np(c.text) for c in doc.noun_chunks if len(norm_np(c.text))>=2})
        seeds,how=seed_nodes(qnps,adj,df)
        if not seeds:return []
        r=np.zeros(N)
        tot=0.0
        sm={}
        for n in seeds:
            sm[n]=sm.get(n,0)+1.0/max(df.get(n,1),1)
        tot=sum(sm.values())
        for n,mass in sm.items():
            r[idx[('e',n)]]=mass/tot
        x=r.copy()
        for it in range(maxiter):
            xn=damping*r+(1-damping)*(M@x)
            if np.abs(xn-x).sum()<tol:
                x=xn;break
            x=xn
        pm=[(x[idx[('p',d)]],d) for d in pool]
        pm.sort(key=lambda z:-z[0])
        return pm[:100]

    for q in qids[:3]:graph_retrieve_ppr(queries[q])
    lat_ppr_only=[]
    # measure PPR-only (seed precomputed) vs full-incl-spacy
    seedcache={}
    for q in qids:
        doc=nlp(queries[q].lower())
        qnps=sorted({norm_np(c.text) for c in doc.noun_chunks if len(norm_np(c.text))>=2})
        seeds,how=seed_nodes(qnps,adj,df)
        seedcache[q]=(seeds)
    def ppr_from_seeds(seeds,damping=0.5):
        if not seeds:return []
        sm={}
        for n in seeds:sm[n]=sm.get(n,0)+1.0/max(df.get(n,1),1)
        tot=sum(sm.values());r=np.zeros(N)
        for n,mass in sm.items():r[idx[('e',n)]]=mass/tot
        x=r.copy()
        for it in range(100):
            xn=damping*r+(1-damping)*(M@x)
            if np.abs(xn-x).sum()<1e-6:x=xn;break
            x=xn
        return x
    for q in qids[:3]:ppr_from_seeds(seedcache[q])
    for q in qids:
        t1=time.perf_counter()
        x=ppr_from_seeds(seedcache[q])
        lat_ppr_only.append((time.perf_counter()-t1)*1000)
    lat_gfull=[]
    for q in qids:
        t1=time.perf_counter()
        graph_retrieve_ppr(queries[q])
        lat_gfull.append((time.perf_counter()-t1)*1000)

    def stats(v):
        v=np.array(v)
        return {'mean':round(float(v.mean()),3),'p50':round(float(np.percentile(v,50)),3),'p95':round(float(np.percentile(v,95)),3)}
    rep={
     'setting':'fixed 1000-doc pool, 240 dev queries, CPU identical hardware, scipy CSR PPR, bge-small 384d fp32',
     'dense_scan_only_ms':stats(lat_scan),
     'dense_incl_query_embedding_ms':stats(lat_full),
     'graph_ppr_only_ms':stats(lat_ppr_only),
     'graph_incl_spacy_seed_ms':stats(lat_gfull),
     'graph_nodes':N,'graph_edges':int(M.nnz/2),
     'note':'graph_incl includes spaCy NP parse of query (~ms); dense_incl includes neural query encoding (~10-30ms CPU). scan_only/ppr_only are bare algorithm cores.',
     'elapsed':round(time.time()-t0,1)
    }
    json.dump(rep,open('/home/ubuntu/cework/benchmark/latency-memory/report-v2.json','w'),indent=1)
    print(json.dumps(rep,indent=1))

if __name__=='__main__':
    main()
