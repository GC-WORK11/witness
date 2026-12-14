#!/usr/bin/env python3
"""Score CE-reranked MuSiQue arms against frozen qrels, same metric code as verify_frozen."""
import json, math
import numpy as np

FR = '/home/ubuntu/repos/witness/benchmark/musique/frozen'
SENTINEL = 65535
ARMS_BASE = {'dense': 0, 'normsum': 2, 'graph': 5}

def dcg_binary(got, rel, k):
    return sum(1.0/math.log2(i+2) for i, d in enumerate(got[:k]) if d in rel)
def ndcg(got, rel, k):
    ideal = sum(1.0/math.log2(i+2) for i in range(min(len(rel), k)))
    return dcg_binary(got, rel, k)/ideal if ideal else 0.0
def recall(got, rel, k):
    return len(set(got[:k]) & rel)/len(rel) if rel else 0.0

zq = np.load(f'{FR}/musique-qrels.acab57dffe7cba6ef4e1c119dbe4073f64d6e1c917c49ff546de40894de6cb80.npz')
zr = np.load(f'{FR}/musique-rankings-top100.473a04ddf88d1ec82053db24af3433da5cc33d6d966d81a0845642011200a27f.npz')
qrels_arr = zq['qrels'][:]
n = qrels_arr.shape[0]
relsets = [{int(x) for x in qrels_arr[qi] if int(x) != SENTINEL} for qi in range(n)]

ce = np.load('musique-ce-reranked.npz')
ranking_all = zr['ranking_content_index'][:]

def score_ordering(order):
    rows = []
    for qi in range(n):
        got = [int(x) for x in order[qi] if int(x) != SENTINEL]
        rel = relsets[qi]
        rows.append({'ndcg10': ndcg(got, rel, 10), 'recall10': recall(got, rel, 10),
                     'recall5': recall(got, rel, 5), 'recall2': recall(got, rel, 2)})
    return rows

def means(rows):
    return {k: sum(r[k] for r in rows)/len(rows) for k in rows[0]}

out = {}
for arm, ai in ARMS_BASE.items():
    out[f'{arm} (no CE)'] = means(score_ordering(ranking_all[ai]))
    out[f'{arm} + CE'] = means(score_ordering(ce[arm]))

# pairwise wlt on ndcg10 for headline comparisons
def wlt(a, b):
    vals = [x['ndcg10']-y['ndcg10'] for x, y in zip(a, b)]
    return {'wins': sum(v > 0 for v in vals), 'losses': sum(v < 0 for v in vals), 'ties': sum(v == 0 for v in vals), 'mean_diff': sum(vals)/len(vals)}

per = {}
for arm in ARMS_BASE:
    per[f'{arm} (no CE)'] = score_ordering(ranking_all[ARMS_BASE[arm]])
    per[f'{arm} + CE'] = score_ordering(ce[arm])

comps = {}
for comp in [('graph + CE', 'dense (no CE)'), ('graph + CE', 'normsum + CE'), ('graph + CE', 'dense + CE'), ('normsum + CE', 'dense + CE')]:
    comps[f'{comp[0]} vs {comp[1]}'] = wlt(per[comp[0]], per[comp[1]])


# union pool across all three arms keyed by best CE score
scores_npz = np.load('musique-ce-scores.npz')
enc = scores_npz['keys']; vals = scores_npz['values']
pairscore = {}
for e, v in zip(enc, vals):
    qi = int(e) // 21100; pj = int(e) % 21100
    pairscore[(qi, pj)] = float(v)
union_order = np.zeros((n, 100), dtype=np.uint16)
for qi in range(n):
    cand = {}
    for ai in ARMS_BASE.values():
        for pj in ranking_all[ai, qi]:
            pj = int(pj)
            s = pairscore.get((qi, pj))
            if s is not None and (pj not in cand or s > cand[pj]):
                cand[pj] = s
    rows = sorted(cand.items(), key=lambda x: (-round(x[1], 6), x[0]))[:100]
    for i, (pj, _s) in enumerate(rows):
        union_order[qi, i] = pj
out['union-pool + CE'] = means(score_ordering(union_order))
per['union-pool + CE'] = score_ordering(union_order)
comps['union-pool + CE vs dense (no CE)'] = wlt(per['union-pool + CE'], per['dense (no CE)'])
comps['union-pool + CE vs normsum + CE'] = wlt(per['union-pool + CE'], per['normsum + CE'])

result = {'means': out, 'comparisons': comps, 'queries': n}

json.dump(result, open('musique-ce-analysis.json', 'w'), indent=1)
for k, v in out.items():
    print(f"{k}: ndcg10={v['ndcg10']:.4f} recall10={v['recall10']:.4f}")
print('---')
for k, v in comps.items():
    print(f"{k}: mean_diff={v['mean_diff']:+.4f} wins={v['wins']} losses={v['losses']}")
