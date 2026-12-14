"""Traversal-arm benchmark execution, selectivity-ordered: frozen shared query-only plans
executed against the HydraDB facet graph. Per group: expand the rarest key seed-anchored,
then verify remaining keys per candidate by reverse edge expansion (point-selective reads).
Hot keys are never expanded — HydraDB admission control and query timeouts make unselective
expansion infeasible, measured and documented. Strict equality semantics identical to the
flat-SQL arm; residuals unsatisfiable and reported. Latency measured per query.

Usage: eval_graph_traversal.py <rows.jsonl> <out.json> [limit]
"""
import os
import asyncio, json, sys, time, re

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.queryparse import parse
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY
from selfgraph.ids import entity_id

URI = 'bolt://127.0.0.1:27687'
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/node2-token').read().strip()
NS = 'quest-facets-graph-v1'
CKPT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl'
CARDS = json.load(open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/facet-cardinalities.json'))

FID2KEY = {}
for _line in open(CKPT):
    _r = json.loads(_line)
    for _k in _r['facets']:
        FID2KEY[entity_id('Facet', _k)] = _k


def keyset_strings(fid_set):
    return {FID2KEY[f] for f in fid_set if f in FID2KEY}


SEED_CACHE: dict[str, list] = {}
SEED_LOCKS: dict[str, asyncio.Event] = {}


async def expand_seed(store, key, cap=20000):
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
                                       from_id=entity_id('Facet', key), current_only=True, limit=cap)
        SEED_CACHE[key] = [r['to_id'] for r in rows]
    finally:
        SEED_LOCKS.pop(key, None)
        ev.set()
    return SEED_CACHE.get(key, [])


async def doc_keys_batch(store, doc_eids):
    """Parallel bounded reverse expansion per candidate — to_in batch scans hit query timeouts at scale.
    A doc whose lookup fails after retries is excluded and counted; it never silently
    verifies as keyless. Callers surface the failure count as 'partial' status."""
    out = {}
    failed = set()
    sem = asyncio.Semaphore(32)

    async def one(doc):
        async with sem:
            for attempt in range(3):
                try:
                    rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                                   to_id=doc, current_only=True, limit=100)
                    out[doc] = {r['from_id'] for r in rows}
                    return
                except Exception:
                    if attempt == 2:
                        failed.add(doc)
                    else:
                        await asyncio.sleep(0.5 * (attempt + 1))
    await asyncio.gather(*[one(d) for d in doc_eids])
    return out, failed


async def run_group(store, keys, residuals):
    """Return candidate doc entity ids satisfying ALL keys and ALL residual words
    (residual evidence = substring of the doc's original facet keys), plus diagnostics."""
    ordered = sorted(keys, key=lambda k: CARDS.get(k, 0))
    seed = ordered[0]
    seed_card = CARDS.get(seed, 0)
    if seed_card > 20000:
        return None, {'reason': 'infeasible-seed', 'seed': seed, 'seed_cardinality': seed_card}
    candidates = await expand_seed(store, seed)
    rest = ordered[1:]
    if not rest and not residuals:
        return candidates, {'seed': seed, 'seed_cardinality': seed_card, 'candidates': len(candidates)}
    keymap, failed = await doc_keys_batch(store, candidates)
    fids = {entity_id('Facet', k) for k in rest}
    satisfied = []
    for doc in candidates:
        fset = keymap.get(doc, set())
        if not fids <= fset:
            continue
        if residuals:
            fv = ' '.join(keyset_strings(fset))
            if not all(re.search(r"\b"+re.escape(w)+r"\b", fv) for w in residuals):
                continue
        satisfied.append(doc)
    return satisfied, {'seed': seed, 'seed_cardinality': seed_card, 'candidates': len(candidates),
                       'verify_failures': len(failed)}


async def main():
    rows_path, out_path = sys.argv[1], sys.argv[2]
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    rows = [json.loads(l) for l in open(rows_path)]
    if limit:
        rows = rows[:limit]
    dup_titles = {x[1] for x in json.load(open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-duplicate-titles.json'))}
    title2idx = {}
    for line in open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl'):
        r = json.loads(line)
        if r['title'] not in title2idx and r['title'] not in dup_titles:
            title2idx[r['title']] = r['idx']
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    qsem = asyncio.Semaphore(8)
    progress = {'done': 0}

    async def eval_one(row):
        async with qsem:
            parsed = parse(row['query'])
            t = time.perf_counter()
            pred_eids = set()
            diag = []
            infeasible = False
            verify_failed = 0
            for group in parsed['positive_groups']:
                keys = sorted({k for c in group for k in c['keys']})
                residuals = sorted({w for c in group for w in c['residual']})
                if not keys:
                    infeasible = True
                    diag.append({'reason': 'infeasible-residual-only-group', 'residuals': residuals})
                    continue
                got, d = await run_group(store, keys, residuals)
                diag.append(d)
                if got is None:
                    infeasible = True
                    continue
                verify_failed += d.get('verify_failures', 0)
                pred_eids.update(got)
            neg_keys = sorted({k for c in parsed['negative'] for k in c['keys']})
            if neg_keys and pred_eids:
                keymap, failed = await doc_keys_batch(store, sorted(pred_eids))
                verify_failed += len(failed)
                for doc in list(pred_eids):
                    fset = keymap.get(doc, set())
                    fv = ' '.join(keyset_strings(fset))
                    excluded = False
                    for clause in parsed['negative']:
                        # strict-evidence-v1: full negative clause must be satisfied to exclude
                        if not (clause['keys'] or clause['residual']):
                            continue
                        keys_ok = all(entity_id('Facet', k) in fset for k in clause['keys'])
                        if keys_ok:
                            keys_ok = all(re.search(r"\b"+re.escape(w)+r"\b", fv) for w in clause['residual'])
                        if keys_ok:
                            excluded = True
                            break
                    if excluded:
                        pred_eids.discard(doc)
            ms = (time.perf_counter() - t) * 1000
            pred_idxs = set()
            for eid in pred_eids:
                if eid.startswith('document:'):
                    try:
                        pred_idxs.add(int(eid[len('document:'):]))
                    except Exception:
                        pass
            gold_idxs = {title2idx[t2] for t2 in row['docs'] if t2 in title2idx}
            tp = len(pred_idxs & gold_idxs)
            p = tp / len(pred_idxs) if pred_idxs else 0.0
            r = tp / len(gold_idxs) if gold_idxs else 0.0
            f1 = 2 * p * r / (p + r) if p + r else 0.0
            resid = [w for g in parsed['positive_groups'] for c in g for w in c['residual']]
            progress['done'] += 1
            if progress['done'] % 20 == 0:
                print('done', progress['done'], flush=True)
            status = 'infeasible' if infeasible and not pred_idxs else 'ok'
            if status == 'ok' and verify_failed:
                status = 'partial'
            return {'query': row['query'][:60], 'n_pred': len(pred_idxs), 'n_gold': len(gold_idxs),
                    'tp': tp, 'f1': round(f1, 4), 'ms': round(ms, 1),
                    'status': status, 'verify_failures': verify_failed,
                    'pred_idxs': sorted(pred_idxs)[:500],
                    'diagnostics': diag,
                    'residuals_unsatisfied': resid}

    gathered = await asyncio.gather(*[eval_one(row) for row in rows], return_exceptions=True)
    results = []
    for row, r in zip(rows, gathered):
        if isinstance(r, Exception):
            results.append({'query': row['query'][:60], 'n_pred': 0, 'n_gold': len(row['docs']),
                            'tp': 0, 'f1': 0.0, 'ms': 0.0, 'status': 'error',
                            'error': str(r)[:200], 'pred_idxs': [], 'diagnostics': [],
                            'residuals_unsatisfied': []})
        else:
            results.append(r)
    mf1 = sum(x['f1'] for x in results) / len(results)
    mms = sum(x['ms'] for x in results) / len(results)
    out = {'rows': len(results), 'mean_f1': round(mf1, 4), 'mean_ms': round(mms, 1),
           'zero_f1': sum(1 for x in results if x['f1'] == 0),
           'infeasible': sum(1 for x in results if x['status'] == 'infeasible'),
           'results': results, 'arm': 'traversal-strict-selectivity-ordered', 'namespace': NS}
    json.dump(out, open(out_path, 'w'), indent=1)
    print(json.dumps({k: v for k, v in out.items() if k != 'results'}))
    await store.close()

asyncio.run(main())
