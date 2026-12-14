"""Post-repair fact-parity verification: compares each sampled document's persisted
HAS_FACET edge set in the HydraDB graph against the frozen iter-9 export's facet keyset.
Reports exact-match rate, missing edges (export has, graph lacks), and stale extras
(graph has, export lacks — additive repair cannot remove e.g. buggy-author keys).

Usage: verify_facet_parity.py <sample_n> [seed]
"""
import os
import asyncio, json, random, sys

sys.path.insert(0, '/home/ubuntu/repos/witness')
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY
from selfgraph.ids import entity_id

URI = 'bolt://127.0.0.1:27687'
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/node2-token').read().strip()
NS = 'quest-facets-graph-v1'
CKPT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl'


async def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 7
    rows = [json.loads(l) for l in open(CKPT)]
    random.seed(seed)
    sample = random.sample(rows, min(n, len(rows)))
    for _pi, _r in enumerate(sample):
        _r['_pos'] = _pi
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    sem = asyncio.Semaphore(32)
    exact = missing_docs = extra_docs = errors = 0
    miss_edges = extra_edges = 0
    miss_hist, extra_hist = {}, {}
    details = []
    evdup_docs = 0
    evdup_rels = 0
    evchecked_docs = 0

    async def one(r):
        nonlocal exact, missing_docs, extra_docs, errors, miss_edges, extra_edges, evdup_docs, evdup_rels, evchecked_docs
        async with sem:
            doc = entity_id('Document', str(r['idx']))
            for attempt in range(3):
                try:
                    es = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY,
                                                 type='HAS_FACET', to_id=doc, current_only=True, limit=500)
                    gset = {e['from_id'] for e in es}
                    break
                except Exception:
                    if attempt == 2:
                        errors += 1
                        return
                    await asyncio.sleep(0.5 * (attempt + 1))
            if r.get('_pos', 999) < 100:
                dup_rels = 0
                for e in es:
                    try:
                        evs = await store.match_nodes(NS, L_EVIDENCE, equals={'target_id': e['id']}, limit=10)
                        if len(evs) > 1:
                            dup_rels += 1
                    except Exception:
                        pass
                evchecked_docs += 1
                if dup_rels:
                    evdup_docs += 1
                    evdup_rels += dup_rels
            jset = {entity_id('Facet', k) for k in r['facets']}
            if gset == jset:
                exact += 1
                return
            miss = jset - gset
            ext = gset - jset
            if miss:
                missing_docs += 1
                miss_edges += len(miss)
                for f in miss:
                    miss_hist[f.split(':', 1)[-1].split('-', 1)[0]] = miss_hist.get(f.split(':', 1)[-1].split('-', 1)[0], 0) + 1
            if ext:
                extra_docs += 1
                extra_edges += len(ext)
                for f in ext:
                    extra_hist[f.split(':', 1)[-1].split('-', 1)[0]] = extra_hist.get(f.split(':', 1)[-1].split('-', 1)[0], 0) + 1
            if len(details) < 10:
                details.append({'idx': r['idx'], 'missing': sorted(miss)[:6], 'extra': sorted(ext)[:6]})

    await asyncio.gather(*[one(r) for r in sample])
    total = len(sample)
    out = {'sample': total, 'exact': exact, 'exact_rate': round(exact / total, 4),
           'docs_with_missing': missing_docs, 'missing_edges': miss_edges,
           'docs_with_extra': extra_docs, 'extra_edges': extra_edges, 'errors': errors,
           'missing_key_prefixes': dict(sorted(miss_hist.items(), key=lambda x: -x[1])[:15]),
           'extra_key_prefixes': dict(sorted(extra_hist.items(), key=lambda x: -x[1])[:15]),
           'details': details,
           'evidence_multiplicity': {'docs_checked': evchecked_docs, 'docs_with_duplicate_evidence': evdup_docs,
                                     'duplicate_evidence_relations': evdup_rels}}
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/facet-parity-postrepair.json', 'w'))


asyncio.run(main())
