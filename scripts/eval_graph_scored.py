"""Scored (weighted) matching executed over the HydraDB facet graph — the graph-side
counterpart of dev_eval_scored2's flat proxy. IDENTICAL semantics: same parse(), same
clause_sat/doc_score imported verbatim, same frozen train-tuned threshold, same
duplicate-title quarantine, same gold mapping. The only difference is fact access:
candidate generation = union of per-key seed expansions (keys with cardinality <= CAP;
hot keys skipped and logged as the candidate budget), per-candidate keyset fetched by
point-selective reverse edge reads, fid->key inverted against the frozen export keyspace.

Usage: eval_graph_scored.py <rows.jsonl> <out.json> [limit] [threshold]
"""
import os
import asyncio, json, sys, time

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.queryparse import parse
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY
from selfgraph.ids import entity_id
from dev_eval_scored2 import clause_sat, doc_score, KEYW

URI = 'bolt://127.0.0.1:27687'
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/node2-token').read().strip()
NS = 'quest-facets-graph-v1'
CKPT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl'
CARDS = json.load(open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/facet-cardinalities.json'))
CAP = 20000
SEED_CACHE: dict[str, list] = {}
SEED_LOCKS: dict[str, asyncio.Event] = {}


async def expand_seed(store, key):
    if key in SEED_CACHE:
        return SEED_CACHE[key]
    while key in SEED_LOCKS:
        await SEED_LOCKS[key].wait()
        if key in SEED_CACHE:
            return SEED_CACHE[key]
    ev = asyncio.Event()
    SEED_LOCKS[key] = ev
    try:
        rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                       from_id=entity_id('Facet', key), current_only=True, limit=CAP)
        SEED_CACHE[key] = [r['to_id'] for r in rows]
    finally:
        SEED_LOCKS.pop(key, None)
        ev.set()
    return SEED_CACHE.get(key, [])


async def doc_keys_batch(store, docs):
    """Batched reverse keyset lookup: one match_edges(to_in=chunk) round trip per ~150 docs
    instead of one per candidate. Returns (keymap, failed_set) — failures counted, never
    silently keyless."""
    out = {}
    failed = set()
    CHUNK = 150
    for attempt in range(3):
        missing = [d for d in docs if d not in out]
        if not missing:
            break
        for i in range(0, len(missing), CHUNK):
            chunk = missing[i:i + CHUNK]
            try:
                rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                               to_in=chunk, current_only=True, limit=CHUNK * 60)
                for r in rows:
                    out.setdefault(r['to_id'], set()).add(r['from_id'])
                for d in chunk:
                    out.setdefault(d, set())
            except Exception:
                if attempt == 2:
                    failed.update(d for d in chunk if d not in out)
                else:
                    await asyncio.sleep(0.5 * (attempt + 1))
    return out, failed


async def main():
    rows_path, out_path = sys.argv[1], sys.argv[2]
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    threshold = float(sys.argv[4]) if len(sys.argv) > 4 else 0.9
    rows = [json.loads(l) for l in open(rows_path)]
    if limit:
        rows = rows[:limit]
    dup_titles = {x[1] for x in json.load(open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-duplicate-titles.json'))}
    title2idx = {}
    fid2key = {}
    for line in open(CKPT):
        r = json.loads(line)
        if r['title'] not in title2idx and r['title'] not in dup_titles:
            title2idx[r['title']] = r['idx']
        for k in r['facets']:
            fid2key[entity_id('Facet', k)] = k
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    qsem = asyncio.Semaphore(6)
    dsem = asyncio.Semaphore(32)
    progress = {'done': 0}

    async def eval_one(row):
        async with qsem:
            parsed = parse(row['query'])
            t = time.perf_counter()
            all_keys = sorted({k for g in parsed['positive_groups'] for c in g for k in c['keys']})
            skipped = [k for k in all_keys if CARDS.get(k, 0) > CAP]
            candidates = set()
            for k in all_keys:
                if CARDS.get(k, 0) > CAP:
                    continue
                candidates.update(await expand_seed(store, k))

            keymap, failed = await doc_keys_batch(store, sorted(candidates))
            verify_failed = len(failed)
            pred_eids = set()
            for doc in candidates:
                if doc in failed:
                    continue
                facets = {fid2key[f] for f in keymap.get(doc, set()) if f in fid2key}
                if doc_score(parsed, facets) >= threshold:
                    pred_eids.add(doc)
            ms = (time.perf_counter() - t) * 1000
            pred_idxs = {int(e[len('document:'):]) for e in pred_eids if e.startswith('document:')}
            gold = {title2idx[t2] for t2 in row['docs'] if t2 in title2idx}
            tp = len(pred_idxs & gold)
            p = tp / len(pred_idxs) if pred_idxs else 0.0
            r = tp / len(gold) if gold else 0.0
            f1 = 2 * p * r / (p + r) if p + r else 0.0
            progress['done'] += 1
            if progress['done'] % 20 == 0:
                print('done', progress['done'], 'cands', len(candidates), flush=True)
            status = 'ok' if not verify_failed else 'partial'
            return {'query': row['query'][:60], 'n_pred': len(pred_idxs), 'n_gold': len(gold),
                    'tp': tp, 'f1': round(f1, 4), 'ms': round(ms, 1), 'status': status,
                    'candidates': len(candidates), 'skipped_keys': skipped,
                    'verify_failures': verify_failed,
                    'pred_idxs': sorted(pred_idxs)[:500]}

    gathered = await asyncio.gather(*[eval_one(row) for row in rows], return_exceptions=True)
    results = []
    for row, r in zip(rows, gathered):
        if isinstance(r, Exception):
            results.append({'query': row['query'][:60], 'n_pred': 0, 'n_gold': len(row['docs']),
                            'tp': 0, 'f1': 0.0, 'ms': 0.0, 'status': 'error',
                            'error': str(r)[:200], 'pred_idxs': []})
        else:
            results.append(r)
    mf1 = sum(x['f1'] for x in results) / len(results)
    mms = sum(x['ms'] for x in results) / len(results)
    out = {'rows': len(results), 'mean_f1': round(mf1, 4), 'mean_ms': round(mms, 1),
           'threshold': threshold, 'arm': 'graph-scored-union-budget20k',
           'namespace': NS, 'results': results}
    json.dump(out, open(out_path, 'w'))
    print(json.dumps({k: v for k, v in out.items() if k != 'results'}))


asyncio.run(main())
