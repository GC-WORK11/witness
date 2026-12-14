"""Graph-v2 pilot: pool-scoped NP graph + specificity-weighted PPR (HippoRAG-exact core).

Per query:
  nodes: passage nodes (pool docs) + phrase nodes (NPs extracted from those docs)
  edges: context edges passage<->phrase weight 1.0, undirected
  seeding: query NPs (spaCy noun_chunks, same normalization) exact-matched to phrase nodes;
           personalization r(n) = 1/df(n), df = pool-local passage frequency (deviation: pool-local not corpus-global);
           fallback if no exact match: phrase nodes sharing any content token with query NPs
  PPR: x <- d*r + (1-d) * A^T_norm x, damping d=0.5 (HippoRAG tuned value), convergence 1e-6, max 100 iters
  passage score: PPR mass at passage node
Fusion: convex alpha*dense_norm + (1-alpha)*ppr_norm, min-max per query, alpha fixed a priori (untuned).
"""
import json, math
import numpy as np
from nputil import norm_np

def build_index(np_rows):
    """np_rows: {pid: [nps]} -> per-passage phrase sets"""
    return np_rows

def specificity(df):
    return {n: 1.0 / c for n, c in df.items()}

def run_ppr(adj, seed_mass, damping=0.5, tol=1e-6, maxiter=100):
    """adj: dict node -> list of (nbr, weight). seed_mass: dict node -> mass (will be normalized).
    Power iteration for undirected weighted graph."""
    nodes = list(adj.keys())
    if not nodes:
        return {}
    idx = {n: i for i, n in enumerate(nodes)}
    N = len(nodes)
    # row-normalized transition: from j to i prob = w(j,i)/sum_w(j)
    deg = {}
    for n in nodes:
        deg[n] = sum(w for _, w in adj[n]) or 1.0
    r = np.zeros(N)
    tot = sum(seed_mass.values())
    if tot <= 0:
        return {}
    for n, m in seed_mass.items():
        if n in idx:
            r[idx[n]] = m / tot
    x = r.copy()
    for it in range(maxiter):
        xn = damping * r.copy()
        # propagate: xn[i] += (1-d) * sum_j x[j] * w(j,i)/deg[j]
        acc = np.zeros(N)
        for j in nodes:
            xj = x[idx[j]]
            if xj == 0:
                continue
            dj = deg[j]
            for i, w in adj[j]:
                acc[idx[i]] += xj * w / dj
        xn += (1 - damping) * acc
        delta = np.abs(xn - x).sum()
        x = xn
        if delta < tol:
            break
    return {n: float(x[idx[n]]) for n in nodes}

def build_pool_graph(pool_docs, np_map):
    """pool_docs: list of doc ids in the query's pool.
    Returns adj dict for nodes: ('p',doc) passage nodes, ('e',np) phrase nodes."""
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

def seed_nodes(query_nps, adj, df):
    exact = [n for n in query_nps if ('e', n) in adj]
    if exact:
        return exact, 'exact'
    # token-overlap fallback
    qtokens = set()
    for n in query_nps:
        qtokens.update(n.split())
    fallback = []
    for node in adj:
        if node[0] == 'e' and qtokens & set(node[1].split()):
            fallback.append(node[1])
    return fallback, 'token-overlap'
