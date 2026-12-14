"""Pilot v4 — coverage-aware substitution policy, redesigned from v3 dev errors.

v3 finding: blind insertion after anchor displaces strong dense docs (recall@2 91.3->87.2,
recovery 638 vs breakage 585). v4 policy: evidence-set construction within fixed top-10.

Mechanism:
  1. Compute per-doc coverage for dense top-10 (terms from question).
  2. uncovered = question terms no dense top-10 doc covers.
  3. Bridges = fwd+rev neighbors of top-5 anchors (budget 24 examined).
     Bridge value = terms it covers that are uncovered after dense top-10 (new_unc).
  4. Substitution: a bridge enters top-10 ONLY by replacing the WEAKEST dense top-10 doc —
     weakest = zero unique coverage (all its covered terms are covered by other top-10 docs),
     tie-break lowest dense rank. If no weak doc, no substitution (abstain).
     Gate: |new_unc| >= 1 and bridge_score >= margin. At most 2 substitutions per query.
  5. Positions 11-100 unchanged.

Arms: dense / graph / shuffled(stratified) / randomtail (substitute random same-stratum
  doc instead of bridge — tests whether ANY substitution helps, the strongest causal control
  on the substitution policy itself).
"""
import sys, os, json, random, time, pickle, sqlite3
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pilot import load_dev, content_terms

H = os.environ.get('HOTPOTQA_LEGACY_DIR', os.path.join(os.getcwd(), 'data', 'hotpotqa-legacy'))

def cov(terms, lowtext):
    return {t for t in terms if t in lowtext}

class V4:
    def __init__(self):
        t0 = time.perf_counter()
        e = pickle.load(open(f'{H}/edges2-adj.pkl', 'rb'))
        self.fwd, self.rev, self.indeg = e['fwd'], e['rev'], e['indeg']
        self.corpus = pickle.load(open(f'{H}/corpus-lowered.pkl', 'rb'))
        print('loaded', f'{time.perf_counter()-t0:.0f}s', flush=True)
        self._shuffle_map = None

    def fetch(self, did):
        return self.corpus.get(str(did))

    def build_shuffle(self, seed=13):
        from collections import defaultdict
        rng = random.Random(seed)
        db = sqlite3.connect(f'{H}/title-index.sqlite')
        rows = db.execute('SELECT id, title FROM docs').fetchall()
        db.close()
        titles = {str(i): t for i, t in rows}
        def idec(x):
            return min(self.indeg.get(x, 0).bit_length(), 9)
        def ldec(x):
            return min(len(titles.get(x, '') or '') // 8, 9)
        strata = defaultdict(list)
        for x in titles:
            strata[(idec(x), ldec(x))].append(x)
        smap = {}
        for members in strata.values():
            perm = list(members)
            rng.shuffle(perm)
            for a, b in zip(members, perm):
                smap[a] = b
        self._shuffle_map = smap
        print('shuffle built', flush=True)

    def augment(self, qtext, dense_rows, mode='graph', budget=24, margin=1.0, max_subs=2):
        """mode: graph | shuffled | randomtail"""
        terms = set(content_terms(qtext))
        base = [str(d) for d, _ in dense_rows]
        if not terms:
            return base, [], 'abstain:no_terms'
        top10 = base[:10]
        texts = {d: self.fetch(d) for d in top10}
        covs = {d: cov(terms, t) for d, t in texts.items() if t}
        covered_any = set().union(*covs.values()) if covs else set()
        uncovered = terms - covered_any
        if not uncovered:
            return base, [], 'abstain:top10_covers_all'
        # unique coverage per top-10 doc
        unique = {}
        for d, c in covs.items():
            others = set().union(*[x for k, x in covs.items() if k != d]) if len(covs) > 1 else set()
            unique[d] = c - others
        weak_positions = [i for i, d in enumerate(top10) if not unique.get(d)]
        if not weak_positions:
            return base, [], 'abstain:no_weak_slot'
        # gather bridges
        smap = self._shuffle_map if mode == 'shuffled' else None
        cand = {}
        examined = 0
        dense_ids = set(base)
        anchors = top10[:5]
        for ai, aid in enumerate(anchors):
            if examined >= budget:
                break
            targets = [(dst, 'fwd', surf) for dst, surf, s, e in self.fwd.get(aid, [])]
            targets += [(src, 'rev', None) for src in self.rev.get(aid, [])]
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
                txt = self.fetch(tid)
                if txt is None:
                    continue
                examined += 1
                tcov = cov(terms, txt)
                new_unc = tcov & uncovered
                score = 2.0 * len(new_unc) + 0.5 * len(tcov)
                if tid not in cand or score > cand[tid][0]:
                    cand[tid] = (score, {'target': tid, 'via_anchor': aid, 'direction': direction,
                                         'surface': surf, 'new_terms': sorted(new_unc)})
        if mode == 'randomtail':
            # substitute random same-stratum docs regardless of coverage — pure policy control
            rng = random.Random(hash(base[0]) & 0xffffffff)
            picks = []
            for pos in weak_positions[:max_subs]:
                t = smap_target = self._shuffle_map.get(top10[pos], None) if self._shuffle_map else None
                if t and t not in dense_ids:
                    picks.append((pos, t))
            if not picks:
                return base, [], 'abstain:no_random_pick'
            result = list(base)
            for pos, t in picks:
                result[pos] = t
            return result, [], 'substituted_random'
        ranked = sorted(cand.values(), key=lambda x: -x[0])
        qualifying = [(s, i) for s, i in ranked if len(i['new_terms']) >= 1 and s >= margin]
        if not qualifying:
            return base, [], 'abstain:no_qualifying_bridge'
        result = list(base)
        subs = 0
        ev = []
        used_positions = []
        for s, info in qualifying:
            if subs >= max_subs or len(used_positions) >= len(weak_positions):
                break
            pos = weak_positions[len(used_positions)]
            result[pos] = info['target']
            used_positions.append(pos)
            ev.append(dict(info, replaced=base[pos], position=pos))
            subs += 1
        status = 'substituted' if subs else 'abstain:no_qualifying_bridge'
        return result, ev, status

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
    print('dense queries:', len(cands), flush=True)
    arms = ('dense', 'graph', 'shuffled', 'randomtail')
    out_rankings = {arm: open(f'{H}/v4-rankings-{arm}.jsonl', 'w') for arm in arms}
    evf = open(f'{H}/v4-evidence.jsonl', 'w')
    nrows = 0
    for n, qid in enumerate(sorted(cands.keys())):
        qt = queries.get(qid)
        if not qt:
            continue
        dense_rows = cands[qid]
        base = [str(d) for d, _ in dense_rows]
        ranking_g, ev, status = v4.augment(qt, dense_rows, mode='graph')
        ranking_s, _, _ = v4.augment(qt, dense_rows, mode='shuffled')
        ranking_r, _, _ = v4.augment(qt, dense_rows, mode='randomtail')
        scoremap = {str(d): s for d, s in dense_rows}
        for arm, ranking in (('dense', base), ('graph', ranking_g), ('shuffled', ranking_s), ('randomtail', ranking_r)):
            w = out_rankings[arm]
            for rank, did in enumerate(ranking[:100], 1):
                w.write(json.dumps({'query_id': qid, 'rank': rank, 'doc_id': did, 'score': scoremap.get(did, 0.0)}) + '\n')
        evf.write(json.dumps({'query_id': qid, 'status': status, 'subs': ev[:3]}) + '\n')
        nrows += 1
        if n % 1000 == 0:
            print('v4-eval', n, f'{time.perf_counter()-t0:.0f}s', flush=True)
    for w in out_rankings.values():
        w.close()
    evf.close()
    print('V4-DONE', nrows, f'{time.perf_counter()-t0:.0f}s', flush=True)

if __name__ == '__main__':
    main()
