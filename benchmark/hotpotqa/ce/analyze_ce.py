#!/usr/bin/env python3
"""Analyze CE rerank frozen artifacts with repository-relative paths.

This script is intentionally self-contained for public reproduction: it scores the
shipped frozen artifacts, materializing compressed `.jsonl.zst` inputs when needed,
and independently rebuilds the documented cap-100 union artifact as a byte-equality
cross-check. It does not run cross-encoder inference or regenerate candidates.
"""
import hashlib, json, os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HP = ROOT / 'benchmark' / 'hotpotqa'
EV = ROOT / 'benchmark' / 'evidence' / 'hotpotqa-frozen-rankings-v1'
OUT_DIR = Path(os.environ.get('CE_ANALYSIS_OUT', ROOT / 'benchmark' / 'benchmark-out' / 'hotpotqa' / 'ce'))
OUT_DIR.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(EV))
from frozen_blob import materialize  # noqa: E402

QRELS = EV / 'hotpotqa-dev-qrels.sha256-64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439.parquet'
DENSE_BASE = 'dense-cohere-embed-english-v3-dev-top100.sha256-7b7a7c52934dcddfc921d4f650552a79b15666cfa2773ba71b6b644caef3a1e0.jsonl'
GRAPHON_BASE = 'alpha075-depth1000-graph-on-final-top100.sha256-7470189a6608f8313de4ef85a0f7d1ced12d935970412cd40bea02d257835c36.jsonl'
DENSE_CE = 'dense-ce-bge-reranker-v2m3-dev-top100.sha256-0e6e231d6e2455dbcc8337d25ad5471d9cf06221511cf8888d06451f9a90e5ca.jsonl'
GRAPHON_CE = 'graphon-ce-bge-reranker-v2m3-dev-top100.sha256-4a4f02f866d39eed487bb12ab4239f4418ccf83f23961745b99f395613b044c5.jsonl'
UNION_CE = 'unionpool-ce-bge-reranker-v2m3-dev-top100.sha256-3218b62f1ffc0627d39044af0de1352be7e62b93cf735a14cf289ab98fa7b1f6.jsonl'
UNION_SHA = '3218b62f1ffc0627d39044af0de1352be7e62b93cf735a14cf289ab98fa7b1f6'

EXPECTED_METRICS = {
    'dense-only (published baseline)': {'ndcg_cut_10': 0.7232705932421424, 'ndcg_cut_100': 0.7493705865656105, 'ndcg_cut_2': 0.6560422134029673, 'recall_10': 0.729667706994676, 'recall_100': 0.832201211676152, 'recall_2': 0.5974848540480999},
    'graph-on (published)': {'ndcg_cut_10': 0.7578390034416722, 'ndcg_cut_100': 0.7812178377092193, 'ndcg_cut_2': 0.6822213985032645, 'recall_10': 0.7774004038920507, 'recall_100': 0.8692858454194969, 'recall_2': 0.6249311547640903},
    'dense + CE-rerank-v2m3': {'ndcg_cut_10': 0.8226621546802738, 'ndcg_cut_100': 0.8270528754013098, 'ndcg_cut_2': 0.7800013361108317, 'recall_10': 0.8167798788323848, 'recall_100': 0.832201211676152, 'recall_2': 0.7369194051771617},
    'graph-on + CE-rerank-v2m3': {'ndcg_cut_10': 0.8480922511551465, 'ndcg_cut_100': 0.8531708759183707, 'ndcg_cut_2': 0.8000910615440975, 'recall_10': 0.8515696713787406, 'recall_100': 0.8692858454194969, 'recall_2': 0.7617036901046448},
    'union-pool + CE-rerank-v2m3': {'ndcg_cut_10': 0.8492806243828884, 'ndcg_cut_100': 0.8547363022206876, 'ndcg_cut_2': 0.8003872148748787, 'recall_10': 0.8536809252799706, 'recall_100': 0.8728657976868001, 'recall_2': 0.7619790710482834},
}

ARMS = {
    'dense-only (published baseline)': DENSE_BASE,
    'graph-on (published)': GRAPHON_BASE,
    'dense + CE-rerank-v2m3': DENSE_CE,
    'graph-on + CE-rerank-v2m3': GRAPHON_CE,
    'union-pool + CE-rerank-v2m3': UNION_CE,
}

def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 22), b''):
            h.update(chunk)
    return h.hexdigest()

def score(path):
    r = subprocess.run([
        sys.executable, str(HP / 'score_pytrec.py'), '--qrels', str(QRELS),
        '--ranking', str(path), '--expect-k', '100'
    ], capture_output=True, text=True)
    if r.returncode != 0:
        return {'error': (r.stderr or r.stdout)[-1000:]}
    d = json.loads(r.stdout)
    return d['means']

def load(path):
    rows = {}
    with open(path) as f:
        for line in f:
            d = json.loads(line)
            rows.setdefault(d['query_id'], {})[d['doc_id']] = d['score']
    return rows

materialized = {artifact: str(materialize(str(EV), artifact)) for artifact in sorted(set(ARMS.values()))}
out = {label: score(materialized[artifact]) for label, artifact in ARMS.items()}
metric_mismatches = {label: {'expected': EXPECTED_METRICS[label], 'actual': out[label]} for label in ARMS if out[label] != EXPECTED_METRICS[label]}

# Independently rebuild the union pool using the documented best-score rule and
# the documented cap at exactly 100 rows per query; require byte equality with the
# shipped frozen artifact.
da = load(materialized[DENSE_CE])
ga = load(materialized[GRAPHON_CE])
union_path = OUT_DIR / 'hotpotqa-unionpool-ce-v2m3-top100.rebuilt.jsonl'
with open(union_path, 'w') as f:
    for q in sorted(set(da) | set(ga)):
        merged = dict(da.get(q, {}))
        for doc, s in ga.get(q, {}).items():
            if doc not in merged or s > merged[doc]:
                merged[doc] = s
        ordered = sorted(merged.items(), key=lambda x: (-round(x[1], 6), x[0]))[:100]
        for rank, (doc, s) in enumerate(ordered, 1):
            f.write(json.dumps({'query_id': q, 'rank': rank, 'doc_id': doc, 'score': s}) + '\n')
rebuilt_sha = sha256(union_path)
out['_union_rebuild'] = {
    'path': str(union_path),
    'sha256': rebuilt_sha,
    'expected_sha256': UNION_SHA,
    'byte_exact_to_shipped_union': rebuilt_sha == UNION_SHA,
}
out['_expected_metrics_match'] = not metric_mismatches
if metric_mismatches:
    out['_metric_mismatches'] = metric_mismatches
if rebuilt_sha != UNION_SHA:
    out['_fatal'] = 'rebuilt cap-100 union does not match shipped frozen artifact'
if metric_mismatches:
    out['_fatal'] = 'recomputed CE metrics do not exactly match pinned published values'

res = json.dumps(out, indent=1, sort_keys=True)
(OUT_DIR / 'ce-analysis.json').write_text(res + '\n')
print(res)
raise SystemExit(0 if rebuilt_sha == UNION_SHA and not metric_mismatches and '_fatal' not in out else 2)
