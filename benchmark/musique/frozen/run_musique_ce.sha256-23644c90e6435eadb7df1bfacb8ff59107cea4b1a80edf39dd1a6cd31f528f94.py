#!/usr/bin/env python3
"""CE rerank of frozen MuSiQue untouched-cohort candidates — dense/normsum/graph arms.
Pairs deduped across arms in one inference pass; per-arm rankings written after."""
import json, sys, time
import numpy as np

sys.path.insert(0, '/home/ubuntu/repos/witness/witness-sdk')
from witness.rerank import CrossEncoder

FR = '/home/ubuntu/repos/witness/benchmark/musique/frozen'
npz = np.load(f'{FR}/musique-rankings-top100.473a04ddf88d1ec82053db24af3433da5cc33d6d966d81a0845642011200a27f.npz')
ranks = npz['ranking_content_index']  # (8, 2417, 100)
ARMS = {'dense': 0, 'normsum': 2, 'graph': 5}

passages = [json.loads(l) for l in open('eval_passages.jsonl')]
p2c = {int(k): v for k, v in json.load(open('content-to-passage-map.json')).items()}  # content index -> passage file index
queries = [json.loads(l) for l in open('musique_dev_processed.jsonl')]
assert len(passages) == 21100 and len(queries) == 2417

# collect unique (qi, passage_idx) pairs across the three arms
pairset = {}
for arm, ai in ARMS.items():
    for qi in range(2417):
        for pj in ranks[ai, qi]:
            pairset[(qi, int(pj))] = None
print('unique pairs:', len(pairset), flush=True)

ce = CrossEncoder()
keys = sorted(pairset.keys())
t0 = time.time()
scores = {}
BATCH = 2000
for i in range(0, len(keys), BATCH):
    chunk = keys[i:i+BATCH]
    pairs = [(queries[qi]['question'], passages[p2c[pj]]['title'] + '\n' + passages[p2c[pj]]['text']) for qi, pj in chunk]
    sc = ce.score_pairs(pairs)
    for k, s in zip(chunk, sc):
        scores[k] = s
    if (i // BATCH) % 10 == 0:
        rate = (i + len(chunk)) / (time.time() - t0)
        eta = (len(keys) - i) / max(rate, 1) / 60
        print(f'{i+len(chunk)}/{len(keys)} rate {rate:.0f}/s eta {eta:.1f}min', flush=True)

enc = np.array([qi*21100+pj for qi,pj in keys], dtype=np.uint32)
np.savez('musique-ce-scores.npz', keys=enc, values=np.array([scores[k] for k in keys], dtype=np.float32))
print('scores saved', flush=True)

# per-arm reranked orderings
out = {}
for arm, ai in ARMS.items():
    order = np.zeros((2417, 100), dtype=np.uint16)
    for qi in range(2417):
        cand = [(int(pj), scores[(qi, int(pj))]) for pj in ranks[ai, qi]]
        cand.sort(key=lambda x: (-round(x[1], 6), x[0]))
        order[qi] = [c[0] for c in cand]
    out[arm] = order
np.savez('musique-ce-reranked.npz', **out)
print('reranked orderings saved')
