"""Full QUEST corpus ingestion into HydraDB via SelfGraph-compatible direct bulk writes.

Null-stripped properties avoid the quadratic Evidence pre-read measured in gate-002.
Checkpointed per batch; resumable. Honest throughput measurement artifact.
"""
import asyncio, json, sys, time, zipfile
from datetime import datetime, timezone

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.extractors import FilmCreditExtractor
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph.models import ParsedDocument, Evidence
from selfgraph.ids import (source_node_id, source_version_id, content_hash, entity_id,
                           relation_id, evidence_id, normalize_source_text)
from selfgraph._serde import (L_SOURCE, L_SOURCE_VERSION, L_ENTITY, L_EVIDENCE, to_iso,
                              encode_entity_props, encode_relation_props, encode_evidence_props)
from selfgraph import _ops

import os
URI = os.environ.get('WITNESS_BOLT_URI', 'bolt://127.0.0.1:17687')
TOKEN = os.environ.get('WITNESS_BOLT_TOKEN') or open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip()
NS = sys.argv[1] if len(sys.argv) > 1 else 'quest-full-v1'
BATCH = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
LIMIT = int(sys.argv[3]) if len(sys.argv) > 3 else 0
STATE = fos.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/ingest-{NS}.state.json'
OUT = fos.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/ingest-{NS}.jsonl'


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}


async def ingest_batch(store, rows, ex, created):
    entities, relations, evidence, sources, versions = {}, {}, {}, [], []
    for n, o in rows:
        sid = f'quest-doc-{n}'
        text = normalize_source_text(o['text'])
        sv = source_version_id(sid, content_hash(text.encode()))
        srcnode = source_node_id(sid)
        sources.append((srcnode, {'id': srcnode, 'ns': NS, 'source_id': sid}))
        versions.append((sv, {'id': sv, 'ns': NS, 'source_id': sid, 'media_type': 'text/plain',
                              'created_at': to_iso(created), 'metadata_json': json.dumps({'title': o['title']}, sort_keys=True),
                              'extraction_fingerprint': FilmCreditExtractor.tier}))
        facts = await ex.extract(ParsedDocument(text=text, media_type='text/plain',
                                                metadata={'title': o['title'], 'extractor_source_id': sid}))
        base = Evidence(source_id=sid, source_version=sv, chunk_id=None)
        for ent in facts.entities:
            eid = ent.id or entity_id(ent.type, ent.name)
            rec = entities.setdefault(eid, {'type': ent.type, 'name': ent.name, 'sources': set()})
            rec['sources'].add(sid)
            evid = evidence_id(eid, sid, sv, None, None, None, None)
            evidence[evid] = (eid, base)
        for rel in facts.relations:
            rid = rel.id or relation_id(rel.from_entity, rel.type, rel.to_entity)
            rec = relations.setdefault(rid, {'from': rel.from_entity, 'type': rel.type, 'to': rel.to_entity, 'sources': set()})
            rec['sources'].add(sid)
            for ev in _ops.relation_evidence(list(rel.evidence), [base], source_id=sid, source_version=sv):
                evid = evidence_id(rid, ev.source_id, ev.source_version, ev.chunk_id, ev.quote, ev.start_offset, ev.end_offset)
                evidence[evid] = (rid, ev)
    async with store.transaction():
        await store.upsert_new_nodes(NS, L_SOURCE, sources)
        await store.upsert_new_nodes(NS, L_SOURCE_VERSION, versions)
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
    ex = FilmCreditExtractor()
    done = 0
    try:
        done = json.load(open(STATE))['done']
    except Exception:
        pass
    out = open(OUT, 'a')
    rows = []
    total = 0
    batch_n = 0
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, line in enumerate(f):
                if LIMIT and i >= LIMIT:
                    break
                if i < done:
                    continue
                rows.append((i, json.loads(line)))
                if len(rows) >= BATCH:
                    t = time.perf_counter()
                    for attempt in range(4):
                        try:
                            ne, nr, nev = await ingest_batch(store, rows, ex, datetime.now(timezone.utc))
                            break
                        except Exception as e:
                            if attempt == 3:
                                raise
                            print('batch retry', attempt, type(e).__name__, str(e)[:120], flush=True)
                            await asyncio.sleep(2)
                    dt = time.perf_counter() - t
                    total += len(rows)
                    rec = {'batch': batch_n, 'first': rows[0][0], 'docs': len(rows), 'entities': ne, 'relations': nr,
                           'evidence': nev, 'seconds': dt, 'docs_per_second': len(rows) / dt,
                           'elapsed': time.perf_counter() - started}
                    out.write(json.dumps(rec) + '\n'); out.flush()
                    json.dump({'done': rows[-1][0] + 1}, open(STATE, 'w'))
                    print(rec, flush=True)
                    rows = []; batch_n += 1
    if rows:
        t = time.perf_counter()
        for attempt in range(4):
            try:
                ne, nr, nev = await ingest_batch(store, rows, ex, datetime.now(timezone.utc))
                break
            except Exception as e:
                if attempt == 3:
                    raise
                print('batch retry', attempt, type(e).__name__, str(e)[:120], flush=True)
                await asyncio.sleep(2)
        dt = time.perf_counter() - t
        total += len(rows)
        rec = {'batch': batch_n, 'first': rows[0][0], 'docs': len(rows), 'entities': ne, 'relations': nr,
               'evidence': nev, 'seconds': dt, 'docs_per_second': len(rows) / dt, 'elapsed': time.perf_counter() - started}
        out.write(json.dumps(rec) + '\n'); out.flush()
        json.dump({'done': rows[-1][0] + 1}, open(STATE, 'w'))
        print(rec, flush=True)
    await store.close()
    print({'done_total': total, 'elapsed': time.perf_counter() - started})

asyncio.run(main())
