"""Repair: re-extract supporting-roles-affected documents with extractor v2 and upsert
missing assertions/evidence into quest-full-v1. Measures repair cost vs full re-ingestion.
Honest artifact: repair-log written to gate-002/repair-supporting-roles.jsonl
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

URI = os.environ.get('WITNESS_BOLT_URI', 'bolt://127.0.0.1:27687')
TOKEN = os.environ.get('WITNESS_BOLT_TOKEN') or open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/node2-token').read().strip()
NS = 'quest-full-v1'
OUT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/repair-supporting-roles.jsonl'
INDICES = json.load(open('/tmp/supporting-roles-docs.json'))


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}


async def main():
    started = time.perf_counter()
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    ex = FilmCreditExtractor()
    created = datetime.now(timezone.utc)
    out = open(OUT, 'w')
    wanted = {i for i, _ in INDICES}
    rows = []
    stats = {'docs': 0, 'entities': 0, 'relations': 0, 'evidence': 0}
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, line in enumerate(f):
                if i in wanted:
                    rows.append((i, json.loads(line)))
                if len(rows) >= len(wanted):
                    break
    for n, o in rows:
        sid = f'quest-doc-{n}'
        text = normalize_source_text(o['text'])
        sv = source_version_id(sid, content_hash(text.encode()))
        entities, relations, evidence = {}, {}, {}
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
        stats['docs'] += 1
        stats['entities'] += len(entities)
        stats['relations'] += len(relations)
        stats['evidence'] += len(evidence)
    stats['seconds'] = round(time.perf_counter() - started, 2)
    stats['extractor_tier'] = ex.tier
    out.write(json.dumps(stats) + '\n')
    out.close()
    print(json.dumps(stats))
    await store.close()

asyncio.run(main())
