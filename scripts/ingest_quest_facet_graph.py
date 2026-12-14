"""Ingest QUEST corpus as a facet graph: Document entities keyed by stable quest index,
shared Facet entities keyed by canonical facet key, Facet -[HAS_FACET]-> Document edges
with exact quote/offset evidence re-extracted deterministically at ingest time.
Batch-400 drains within the SelfGraph write lease. Resumable. Honest throughput artifact.
"""
import asyncio, json, sys, time, zipfile
from datetime import datetime, timezone

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.quest.facets import extract_facets
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph.models import Evidence
from selfgraph.ids import (source_node_id, source_version_id, content_hash, entity_id,
                           relation_id, evidence_id, normalize_source_text)
from selfgraph._serde import (L_SOURCE, L_SOURCE_VERSION, L_ENTITY, L_EVIDENCE, to_iso,
                              encode_entity_props, encode_relation_props, encode_evidence_props)

import os
URI = os.environ.get('WITNESS_BOLT_URI', 'bolt://127.0.0.1:27687')
TOKEN = os.environ.get('WITNESS_BOLT_TOKEN') or open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/node2-token').read().strip()
NS = sys.argv[1] if len(sys.argv) > 1 else 'quest-facets-graph-v1'
BATCH = 400
STATE = fos.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/facet-graph-{NS}.state.json'
OUT = fos.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/facet-graph-{NS}.jsonl'


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}


async def ingest_batch(store, rows, created):
    entities, relations, evidence, sources, versions = {}, {}, {}, [], []
    for n, o in rows:
        sid = f'quest-doc-{n}'
        text = normalize_source_text(o['text'])
        sv = source_version_id(sid, content_hash(text.encode()))
        srcnode = source_node_id(sid)
        sources.append((srcnode, {'id': srcnode, 'ns': NS, 'source_id': sid}))
        versions.append((sv, {'id': sv, 'ns': NS, 'source_id': sid, 'media_type': 'text/plain',
                              'created_at': to_iso(created), 'metadata_json': json.dumps({'title': o['title']}, sort_keys=True),
                              'extraction_fingerprint': 'quest-facets-iter6'}))
        doc_eid = entity_id('Document', str(n))
        entities.setdefault(doc_eid, {'type': 'Document', 'name': o['title'], 'properties': {'quest_idx': n}, 'sources': set()})['sources'].add(sid)
        evid = evidence_id(doc_eid, sid, sv, None, None, None, None)
        evidence[evid] = (doc_eid, Evidence(source_id=sid, source_version=sv, chunk_id=None))
        seen_keys = set()
        for key, fstart, fend in extract_facets(o['title'], o['text']):
            if key in seen_keys:
                continue
            seen_keys.add(key)
            facet_eid = entity_id('Facet', key)
            entities.setdefault(facet_eid, {'type': 'Facet', 'name': key, 'properties': {}, 'sources': set()})['sources'].add(sid)
            rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
            relations.setdefault(rid, {'from': facet_eid, 'type': 'HAS_FACET', 'to': doc_eid, 'sources': set()})['sources'].add(sid)
            quote = o['text'][fstart:fend] if 0 <= fstart < fend <= len(o['text']) else key.split(':', 1)[-1]
            ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote,
                          start_offset=fstart, end_offset=fend)
            evi = evidence_id(rid, sid, sv, None, quote, fstart, fend)
            evidence[evi] = (rid, ev)
    async with store.transaction():
        await store.upsert_new_nodes(NS, L_SOURCE, sources)
        await store.upsert_new_nodes(NS, L_SOURCE_VERSION, versions)
        bytype = {}
        for eid, r in entities.items():
            p = strip_nulls(encode_entity_props(ns=NS, id=eid, type=r['type'], name=r['name'], aliases=[],
                                                external_ids={}, properties=r.get('properties', {}), source_count=len(r['sources']),
                                                created_at=created, updated_at=created))
            bytype.setdefault(r['type'], []).append((eid, p))
        for typ, items in bytype.items():
            await store.upsert_new_nodes(NS, L_ENTITY, items, extra_label=typ)
        evrows = []
        for evid, (target, ev) in evidence.items():
            evrows.append((evid, strip_nulls(encode_evidence_props(ns=NS, id=evid, target_id=target, evidence=ev) | {'created_at': to_iso(created)})))
        await store.upsert_new_nodes(NS, L_EVIDENCE, evrows)
        er = []
        for rid, r in relations.items():
            p = strip_nulls(encode_relation_props(ns=NS, id=rid, revision=1, properties={}, event_time=None,
                                                  created_at=created, is_current=True, source_count=len(r['sources'])))
            er.append((r['type'], r['from'], r['to'], p))
        await store.create_edges(NS, L_ENTITY, L_ENTITY, er)
    return len(entities), len(relations), len(evidence)


async def main():
    started = time.perf_counter()
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    done = 0
    try:
        done = json.load(open(STATE))['done']
    except Exception:
        pass
    out = open(OUT, 'a')
    rows = []
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, line in enumerate(f):
                if i < done:
                    continue
                rows.append((i, json.loads(line)))
                if len(rows) >= BATCH:
                    t = time.perf_counter()
                    for attempt in range(4):
                        try:
                            ne, nr, nev = await ingest_batch(store, rows, datetime.now(timezone.utc))
                            break
                        except Exception as e:
                            if attempt == 3:
                                raise
                            await asyncio.sleep(2 * (attempt + 1))
                    sec = time.perf_counter() - t
                    done += len(rows)
                    out.write(json.dumps({'batch': done // BATCH, 'first': done - len(rows), 'docs': len(rows),
                                          'entities': ne, 'relations': nr, 'evidence': nev, 'seconds': round(sec, 2)}) + '\n')
                    out.flush()
                    json.dump({'done': done}, open(STATE, 'w'))
                    rows = []
            if rows:
                ne, nr, nev = await ingest_batch(store, rows, datetime.now(timezone.utc))
                done += len(rows)
                out.write(json.dumps({'batch': 'final', 'docs': len(rows), 'entities': ne, 'relations': nr, 'evidence': nev}) + '\n')
                json.dump({'done': done}, open(STATE, 'w'))
    out.write(json.dumps({'done_total': done, 'elapsed': time.perf_counter() - started}) + '\n')
    out.close()
    print('done', done, 'elapsed', round(time.perf_counter() - started, 1))
    await store.close()

asyncio.run(main())
