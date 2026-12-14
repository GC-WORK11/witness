"""Graph-completion pilot on HotpotQA dev. Implements the precommitted design in
pilot_notes.md. Inputs: dense top-100 candidates JSONL (from B), dev queries+qrels
parquets, title index sqlite, corpus via ranged reads."""
import json, re, sqlite3, sys, random, os
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pyarrow.parquet as pq
from corpus_client import read_row_group

DB = os.environ.get('HOTPOTQA_TITLE_INDEX', os.path.join(os.getcwd(), 'data', 'hotpotqa-legacy', 'title-index.sqlite'))
STOP = set('the a an and or of in on for to is was were are be been by with as at from that this these those it its his her their our your my we you they he she i what which who whom whose when where why how did do does can could should would may might will shall not no'.split())

def content_terms(q):
    return [w for w in re.findall(r"[a-z0-9']+", q.lower()) if w not in STOP and len(w) > 2]

def load_dev():
    q = pq.read_table(os.environ.get('HOTPOTQA_DEV_QUERIES', os.path.join(os.getcwd(), 'data', 'beir-cohere', 'hotpotqa-src', 'hotpotqa', 'queries', 'dev.parquet'))).to_pydict()
    qr = pq.read_table(os.environ.get('HOTPOTQA_DEV_QRELS', os.path.join(os.getcwd(), 'data', 'beir-cohere', 'hotpotqa-src', 'hotpotqa', 'qrels', 'dev.parquet'))).to_pydict()
    gold = {}
    for qid, cid, s in zip(qr['query_id'], qr['corpus_id'], qr['score']):
        if s and int(s) > 0:
            gold.setdefault(qid, set()).add(cid)
    queries = {qid: text for qid, text in zip(q['_id'], q['text'])}
    return queries, gold

class CorpusAccess:
    """Position-aware doc fetch: id -> (shard,row) via sqlite; row group -> cache."""
    def __init__(self):
        self.db = sqlite3.connect(DB, check_same_thread=False)
        self._meta = {}
        self._rgcache = {}
    def locate(self, doc_id):
        r = self.db.execute('SELECT shard, row_in_shard, title FROM docs WHERE id=?', (str(doc_id),)).fetchone()
        return r
    def fetch(self, doc_id):
        loc = self.locate(doc_id)
        if not loc:
            return None
        shard, row, title = loc
        # row group size 10000
        rg = row // 10000
        if (shard, rg) not in self._rgcache:
            if len(self._rgcache) > 24:
                self._rgcache.pop(next(iter(self._rgcache)))
            self._rgcache[(shard, rg)] = read_row_group(shard, rg, ['_id', 'title', 'text'])
        d = self._rgcache[(shard, rg)]
        try:
            i = d['_id'].index(str(doc_id))
        except ValueError:
            return None
        return {'id': str(doc_id), 'title': d['title'][i], 'text': d['text'][i]}

def coverage(terms, text):
    low = ' ' + text.lower() + ' '
    return {t for t in terms if f' {t} ' in low or low[1:].startswith(t) or t in low}

def pilot_one(qid, qtext, candidates, gold_ids, corpus, ti, edge_mode='real', seed=0):
    """One-query pilot step. candidates: [(doc_id, score)] dense top-100.
    Returns dict with rankings per arm and coverage outcomes."""
    terms = content_terms(qtext)
    anchors = candidates[:5]
    anchor_docs = []
    for did, sc in anchors:
        d = corpus.fetch(did)
        if d:
            anchor_docs.append(d)
    covered_terms = set()
    for d in anchor_docs:
        covered_terms |= coverage(terms, d['title'] + ' ' + d['text'])
    uncovered = set(terms) - covered_terms
    # mention neighborhood
    bridges = []
    rng = random.Random(seed)
    for d in anchor_docs:
        hits = find_mentions_ti(d['text'], ti)
        for title, s, e in hits:
            for tid in ti.ids_for_title(title):
                if str(tid) not in {a for a, _ in anchors} and str(tid) != str(d['id']):
                    if edge_mode == 'shuffled':
                        pass  # rewiring applied at eval level
                    bridges.append({'target': str(tid), 'via_anchor': d['id'], 'via_title': title,
                                    'span': [s, e], 'quote': d['text'][s:e]})
    # dedupe bridge targets
    seen = set()
    uniq = []
    for b in bridges:
        if b['target'] not in seen:
            seen.add(b['target'])
            uniq.append(b)
    # score bridges by uncovered-term coverage
    scored = []
    for b in uniq[:60]:
        td = corpus.fetch(b['target'])
        if not td:
            continue
        cov = coverage(uncovered, td['title'] + ' ' + td['text']) if uncovered else coverage(terms, td['title'] + ' ' + td['text'])
        scored.append((len(cov), b, td, sorted(cov)))
    scored.sort(key=lambda x: -x[0])
    # build augmented ranking: keep top-2 dense, insert bridges with cov>0 at positions 3+
    ranking_dense = [did for did, _ in candidates[:10]]
    ranking_aug = [did for did, _ in candidates[:2]]
    inserted = []
    for n, b, td, cov in scored[:4]:
        if n > 0:
            ranking_aug.append(b['target'])
            inserted.append({'target': b['target'], 'cov': cov, 'via_title': b['via_title'], 'quote': b['quote']})
    for did, _ in candidates[2:]:
        if len(ranking_aug) >= 10:
            break
        if did not in ranking_aug:
            ranking_aug.append(did)
    def cov_at(ranking, k=10):
        return len(gold_ids & set(ranking[:k])) / max(len(gold_ids), 1)
    return {'qid': qid, 'n_gold': len(gold_ids),
            'dense_cov10': cov_at(ranking_dense), 'aug_cov10': cov_at(ranking_aug),
            'dense_any10': len(gold_ids & set(ranking_dense)) > 0,
            'aug_any10': len(gold_ids & set(ranking_aug)) > 0,
            'bridges_found': len(scored), 'inserted': inserted[:2],
            'uncovered_terms': sorted(uncovered)[:8]}

def find_mentions_ti(text, ti):
    """Title mentions using the sqlite title set, longest first. Cached in-process."""
    if not hasattr(find_mentions_ti, '_titles'):
        ts = [t for (t,) in ti.db.execute('SELECT DISTINCT title FROM docs').fetchall()]
        ts = sorted((t for t in ts if t and len(t) >= 3), key=len, reverse=True)
        find_mentions_ti._titles = ts
    from mention_graph import find_title_mentions
    return find_title_mentions(text, find_mentions_ti._titles)

if __name__ == '__main__':
    queries, gold = load_dev()
    print('dev queries:', len(queries), 'gold entries:', len(gold))
    per = [len(v) for v in gold.values()]
    print('gold-per-query distribution:', {n: per.count(n) for n in set(per)})
