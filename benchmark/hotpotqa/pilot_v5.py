"""Pilot v5 — bottom-of-top10 insertion only. Never displaces positions 1-8.
Hypothesis: v4 proved substitution of coverage-weak slots evicts gold 77% of the time
because gold second-hop docs are lexically orthogonal to the question. v5 tests whether
displacing ONLY dense positions 8-10 (lowest gold density) preserves precision benefit.
Insertion: up to 2 bridges (new_unc>=1, margin) at positions 9,10 (0-indexed 8,9).
Same edges/budget/arms as v4. randomtail control: random stratified docs at same positions.
"""
import sys, os, json, random, time, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pilot import load_dev, content_terms
from pilot_v4 import V4, cov

H = os.environ.get('HOTPOTQA_LEGACY_DIR', os.path.join(os.getcwd(), 'data', 'hotpotqa-legacy'))

def augment_v5(v4, qtext, dense_rows, mode='graph', budget=24, margin=1.0, max_ins=2, slots=(8, 9)):
    terms = set(content_terms(qtext))
    base = [str(d) for d, _ in dense_rows]
    if not terms:
        return base, [], 'abstain:no_terms'
    top10 = base[:10]
    texts = {d: v4.fetch(d) for d in top10}
    covs = {d: cov(terms, t) for d, t in texts.items() if t}
    covered_any = set().union(*covs.values()) if covs else set()
    uncovered = terms - covered_any
    if not uncovered:
        return base, [], 'abstain:top10_covers_all'
    smap = v4._shuffle_map if mode in ('shuffled', 'randomtail') else None
    cand = {}
    examined = 0
    dense_ids = set(base)
    for ai, aid in enumerate(top10[:5]):
        if examined >= budget:
            break
        targets = [(dst, 'fwd', surf) for dst, surf, s, e in v4.fwd.get(aid, [])]
        targets += [(src, 'rev', None) for src in v4.rev.get(aid, [])]
        seen_t = set()
        for tid, direction, surf in targets:
            if examined >= budget:
                break
            if smap is not None:
                tid = smap.get(str(tid), str(tid))
            tid = str(tid)
            if tid in dense_ids or tid in seen_t:
                continue
            seen_t.add(tid)
            txt = v4.fetch(tid)
            if txt is None:
                continue
            examined += 1
            tcov = cov(terms, txt)
            new_unc = tcov & uncovered
            score = 2.0 * len(new_unc) + 0.5 * len(tcov)
            if tid not in cand or score > cand[tid][0]:
                cand[tid] = (score, {'target': tid, 'via_anchor': aid, 'direction': direction,
                                     'surface': surf, 'new_terms': sorted(new_unc)})
    result = list(base)
    ev = []
    if mode == 'randomtail':
        rng = random.Random(hash(base[0]) & 0xffffffff)
        picks = 0
        for pos in slots:
            if picks >= max_ins:
                break
            t = v4._shuffle_map.get(base[pos]) if v4._shuffle_map else None
            if t and t not in dense_ids:
                result[pos] = t
                picks += 1
        return result, [], 'substituted_random' if picks else 'abstain:no_random'
    ranked = sorted(cand.values(), key=lambda x: -x[0])
    qualifying = [(s, i) for s, i in ranked if len(i['new_terms']) >= 1 and s >= margin]
    if not qualifying:
        return base, [], 'abstain:no_qualifying_bridge'
    ins = 0
    for s, info in qualifying:
        if ins >= max_ins or ins >= len(slots):
            break
        pos = slots[ins]
        result[pos] = info['target']
        ev.append(dict(info, replaced=base[pos], position=pos))
        ins += 1
    return result, ev, 'substituted' if ins else 'abstain:no_qualifying_bridge'

def main():
    t0 = time.perf_counter()
    queries, gold = load_dev()
    v4 = V4()
    v4.build_shuffle()
    cands = {}
    for line in open(f'{H}/dense-dev-top100.jsonl'):
        r = json.loads(line)
        cands.setdefault(r['query_id'], []).append((str(r['doc_id']), r['score']))
    for q in cands:
        cands[q].sort(key=lambda x: -x[1])
    arms = ('dense', 'graph', 'shuffled', 'randomtail')
    out_rankings = {arm: open(f'{H}/v5-rankings-{arm}.jsonl', 'w') for arm in arms}
    evf = open(f'{H}/v5-evidence.jsonl', 'w')
    nrows = 0
    for n, qid in enumerate(sorted(cands.keys())):
        qt = queries.get(qid)
        if not qt:
            continue
        dense_rows = cands[qid]
        base = [str(d) for d, _ in dense_rows]
        rg, ev, status = augment_v5(v4, qt, dense_rows, mode='graph')
        rs, _, _ = augment_v5(v4, qt, dense_rows, mode='shuffled')
        rr, _, _ = augment_v5(v4, qt, dense_rows, mode='randomtail')
        scoremap = {str(d): s for d, s in dense_rows}
        for arm, ranking in (('dense', base), ('graph', rg), ('shuffled', rs), ('randomtail', rr)):
            w = out_rankings[arm]
            for rank, did in enumerate(ranking[:100], 1):
                w.write(json.dumps({'query_id': qid, 'rank': rank, 'doc_id': did, 'score': scoremap.get(did, 0.0)}) + '\n')
        evf.write(json.dumps({'query_id': qid, 'status': status, 'subs': ev[:3]}) + '\n')
        nrows += 1
        if n % 2000 == 0:
            print('v5-eval', n, f'{time.perf_counter()-t0:.0f}s', flush=True)
    for w in out_rankings.values():
        w.close()
    evf.close()
    print('V5-DONE', nrows, f'{time.perf_counter()-t0:.0f}s', flush=True)

if __name__ == '__main__':
    main()
