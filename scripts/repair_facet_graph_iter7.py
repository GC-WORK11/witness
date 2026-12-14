"""Additive facet-graph repair: upgrade quest-facets-graph-v1 rows from extraction v6 to v8.

For every QUEST doc, diff extract_facets(version=8) vs extract_facets(version=6) and upsert
the missing Facet -[HAS_FACET]-> Document edges with quote/offset evidence. Idempotent,
resumable via state file. Writes a per-doc delta ledger for audit.
"""
import os
import asyncio, json, sys, time, zipfile, os
from datetime import datetime, timezone

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.quest.facets import extract_facets
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph.models import Evidence
from selfgraph.ids import (source_version_id, content_hash, entity_id,
                           relation_id, evidence_id, normalize_source_text)
from selfgraph._serde import (L_ENTITY, L_EVIDENCE, to_iso,
                              encode_entity_props, encode_relation_props, encode_evidence_props)

URI = os.environ.get('WITNESS_BOLT_URI', 'bolt://127.0.0.1:27687')
TOKEN = os.environ.get('WITNESS_BOLT_TOKEN') or open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/node2-token').read().strip()
NS = 'quest-facets-graph-v1'
OUT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/facet-graph-iter8-repair.jsonl'
STATE = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/facet-graph-iter8-repair.state.json'
OLD_V, NEW_V = 6, 9
BATCH = 400


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}


async def flush(store, pending, stats, created):
    entities, relations, evidence = {}, {}, {}
    for n, o, deltas in pending:
        sid = f'quest-doc-{n}'
        text = normalize_source_text(o['text'])
        sv = source_version_id(sid, content_hash(text.encode()))
        doc_eid = entity_id('Document', str(n))
        for key, fs, fe in deltas:
            facet_eid = entity_id('Facet', key)
            entities.setdefault(facet_eid, {'type': 'Facet', 'name': key, 'sources': set()})['sources'].add(sid)
            rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
            relations.setdefault(rid, {'from': facet_eid, 'type': 'HAS_FACET', 'to': doc_eid, 'sources': set()})['sources'].add(sid)
            quote = o['text'][fs:fe] if 0 <= fs < fe <= len(o['text']) else key.split(':', 1)[-1]
            ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote, start_offset=fs, end_offset=fe)
            evi = evidence_id(rid, sid, sv, None, quote, fs, fe)
            evidence[evi] = (rid, ev)
    async with store.transaction():
        bytype = {}
        for eid, r in entities.items():
            p = strip_nulls(encode_entity_props(ns=NS, id=eid, type=r['type'], name=r['name'], aliases=[],
                                                external_ids={}, properties={}, source_count=len(r['sources']),
                                                created_at=created, updated_at=created))
            bytype.setdefault(r['type'], []).append((eid, p))
        for typ, items in bytype.items():
            await store.upsert_new_nodes(NS, L_ENTITY, items, extra_label=typ)
        evrows = []
        for evid, (target, ev) in evidence.items():
            evrows.append((evid, strip_nulls(encode_evidence_props(ns=NS, id=evid, target_id=target, evidence=ev) | {'created_at': to_iso(created)})))
        if evrows:
            await store.upsert_new_nodes(NS, L_EVIDENCE, evrows)
        er = []
        for rid, r in relations.items():
            p = strip_nulls(encode_relation_props(ns=NS, id=rid, revision=1, properties={}, event_time=None,
                                                  created_at=created, is_current=True, source_count=len(r['sources'])))
            er.append((r['type'], r['from'], r['to'], p))
        if er:
            await store.create_edges(NS, L_ENTITY, L_ENTITY, er)
    stats['docs_with_delta'] += len(pending)
    stats['edges_added'] += len(relations)
    stats['evidence_added'] += len(evidence)


async def main():
    started = time.perf_counter()
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    created = datetime.now(timezone.utc)
    resume = 0
    if os.path.exists(STATE):
        resume = json.loads(open(STATE).read()).get('done', 0)
    out = open(OUT, 'a')
    stats = {'docs_scanned': resume, 'docs_with_delta': 0, 'edges_added': 0, 'evidence_added': 0}
    pending = []
    n = -1
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            for line in f:
                n += 1
                if n < resume:
                    continue
                o = json.loads(line)
                old = {k for k, _, _ in extract_facets(o.get('title', ''), o['text'], version=OLD_V)}
                new = extract_facets(o.get('title', ''), o['text'], version=NEW_V)
                deltas = [(k, s, e) for k, s, e in new if k not in old]
                if deltas:
                    pending.append((n, o, deltas))
                stats['docs_scanned'] += 1
                if len(pending) >= BATCH or (stats['docs_scanned'] % BATCH == 0 and pending):
                    if pending:
                        await flush(store, pending, stats, created)
                        pending = []
                    json.dump({'done': n + 1}, open(STATE, 'w'))
                    out.write(json.dumps({'through': n, **stats}) + '\n')
                    out.flush()
                    print(json.dumps({'through': n, **stats}), flush=True)
    if pending:
        await flush(store, pending, stats, created)
    stats['seconds'] = round(time.perf_counter() - started, 1)
    out.write(json.dumps({'final': stats, 'from_version': OLD_V, 'to_version': NEW_V}) + '\n')
    out.close()
    print('FINAL', json.dumps(stats))
    await store.close()

asyncio.run(main())
