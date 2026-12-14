#!/usr/bin/env python3
"""Deterministic clustered-bootstrap uncertainty verification for train-vs-dev CE transfer.

No neural inference and no test data: this only rescores frozen dev/train ranking artifacts
against their pinned qrels and recomputes the uncertainty intervals quoted in README.md.
"""
import collections, gzip, json, math, os, sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
EV = ROOT / 'benchmark' / 'evidence' / 'hotpotqa-frozen-rankings-v1'
OUT = ROOT / 'benchmark' / 'benchmark-out' / 'hotpotqa' / 'train-generalization'
sys.path.insert(0, str(EV))
from frozen_blob import materialize  # noqa: E402

DEV_QRELS = EV / 'hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet'
TRAIN_QRELS = HERE / 'qrels-train2000.parquet'
DEV_DENSE = 'dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl'
DEV_CE = 'dense-ce-bge-reranker-v2m3-dev-top100.sha256-0e6e231d6e2455dbcc8337d25ad5471d9cf06221511cf8888d06451f9a90e5ca.jsonl'
BOOTS = 2000


def load_qrels(path):
    out = {}
    for row in pq.read_table(path, columns=['query_id', 'corpus_id']).to_pylist():
        out.setdefault(str(row['query_id']), set()).add(str(row['corpus_id']))
    return out


def load_ranking(path):
    out = {}
    opener = gzip.open if str(path).endswith('.gz') else open
    with opener(path, mode='rt') as f:
        for line in f:
            row = json.loads(line)
            out.setdefault(str(row['query_id']), []).append((int(row['rank']), str(row['doc_id'])))
    return {q: [doc for _, doc in sorted(rows)] for q, rows in out.items()}


def metric(order, rel, k=10):
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(rel), k)))
    ndcg = sum(1 / math.log2(i + 2) for i, doc in enumerate(order[:k]) if doc in rel) / (ideal or 1)
    recall = len(set(order[:k]) & rel) / (len(rel) or 1)
    return ndcg, recall


def per_query(qrels, ranking):
    return {q: metric(ranking[q], rel) for q, rel in qrels.items() if q in ranking}


def shared_gold_clusters(qrels):
    parent = {q: q for q in qrels}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        a, b = find(a), find(b)
        if a != b:
            parent[b] = a

    docs = collections.defaultdict(list)
    for q, rel in qrels.items():
        for doc in rel:
            docs[doc].append(q)
    for queries in docs.values():
        for q in queries[1:]:
            union(queries[0], q)
    clusters = collections.defaultdict(list)
    for q in qrels:
        clusters[find(q)].append(q)
    return list(clusters.values())


def cluster_sumcount(values, qrels):
    sums, counts = [], []
    for cluster in shared_gold_clusters(qrels):
        sums.append(sum(values[q] for q in cluster))
        counts.append(len(cluster))
    return np.array(sums, dtype=float), np.array(counts, dtype=float)


def clustered_mean_bootstrap(values, qrels, rng, boots=BOOTS):
    sums, counts = cluster_sumcount(values, qrels)
    idx = rng.integers(0, len(sums), (boots, len(sums)))
    return sums[idx].sum(axis=1) / counts[idx].sum(axis=1)


def compare_independent(train_values, train_qrels, dev_values, dev_qrels, seed):
    rng = np.random.default_rng(seed)
    tr = clustered_mean_bootstrap(train_values, train_qrels, rng)
    dv = clustered_mean_bootstrap(dev_values, dev_qrels, rng)
    diffs = tr - dv
    return {
        'mean': float(np.mean(diffs)),
        'ci95': [float(np.quantile(diffs, 0.025)), float(np.quantile(diffs, 0.975))],
    }


def margin_difference(train_ce, train_base, train_qrels, dev_ce, dev_base, dev_qrels, idx, seed):
    tr_margin = {q: train_ce[q][idx] - train_base[q][idx] for q in train_ce}
    dv_margin = {q: dev_ce[q][idx] - dev_base[q][idx] for q in dev_ce}
    return compare_independent(tr_margin, train_qrels, dv_margin, dev_qrels, seed)


def main():
    train_qrels = load_qrels(TRAIN_QRELS)
    dev_qrels = load_qrels(DEV_QRELS)
    dev_dense_path = materialize(str(EV), DEV_DENSE)
    dev_ce_path = materialize(str(EV), DEV_CE)
    train_dense_path = HERE / 'dense-train2000.topk.jsonl.gz'
    train_ce_path = HERE / 'dense-train2000-ce.jsonl.gz'

    train_dense = per_query(train_qrels, load_ranking(train_dense_path))
    train_ce = per_query(train_qrels, load_ranking(train_ce_path))
    dev_dense = per_query(dev_qrels, load_ranking(dev_dense_path))
    dev_ce = per_query(dev_qrels, load_ranking(dev_ce_path))

    out = {'bootstraps': BOOTS, 'clustering': 'shared-gold union-find clusters; cluster sums/counts sampled with replacement', 'metrics': {}}
    for idx, name in ((0, 'ndcg10'), (1, 'recall10')):
        tr_d = {q: v[idx] for q, v in train_dense.items()}
        dv_d = {q: v[idx] for q, v in dev_dense.items()}
        tr_c = {q: v[idx] for q, v in train_ce.items()}
        dv_c = {q: v[idx] for q, v in dev_ce.items()}
        out['metrics'][name] = {
            'dense_train_minus_dev': compare_independent(tr_d, train_qrels, dv_d, dev_qrels, 1000 + idx),
            'dense_ce_train_minus_dev': compare_independent(tr_c, train_qrels, dv_c, dev_qrels, 1100 + idx),
            'cascade_margin_train_minus_dev': margin_difference(train_ce, train_dense, train_qrels, dev_ce, dev_dense, dev_qrels, idx, 1200 + idx),
        }
    rendered = json.dumps(out, indent=1, sort_keys=True) + '\n'
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'train-uncertainty.json').write_text(rendered)
    reference = HERE / 'train-uncertainty.json'
    if os.environ.get('WRITE_REFERENCE') == '1':
        reference.write_text(rendered)
    if not reference.exists():
        raise SystemExit('missing frozen train-uncertainty.json reference')
    if reference.read_text() != rendered:
        raise SystemExit('recomputed train uncertainty does not byte-match frozen train-uncertainty.json')
    print(rendered, end='')


if __name__ == '__main__':
    main()
