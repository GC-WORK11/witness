"""Exact scoped reconciliation of the facet graph against the frozen iter-9 export.

For every document: target keyset = frozen export facets. Persisted keyset = current
HAS_FACET edges in the graph. Missing edges+evidence are upserted (spans re-derived by
extract_facets v9); EXTRA edges are deleted with their evidence nodes (additive repair
cannot remove stale extraction-era keys — this is the exactness the additive pass lacks).
After mutation each doc is re-read and MUST match the target exactly or the doc is
recorded as failed and the run fails closed at the end (nonzero exit, full mismatch list).

Stable identities: Document keyed by quest idx, Facet by canonical key, edges by
relation_id(facet,'HAS_FACET',doc), sources/versions unchanged. Resumable via state file.

Usage: reconcile_facet_graph.py [batch_size]
"""
import os
import asyncio, json, sys, time
from datetime import datetime, timezone

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.quest.facets import extract_facets
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import (L_ENTITY, L_SOURCE, L_SOURCE_VERSION, L_EVIDENCE,
                              encode_entity_props, encode_evidence_props, encode_relation_props)
from selfgraph.ids import (source_version_id, content_hash, entity_id,
                           relation_id, evidence_id, normalize_source_text)
from selfgraph.models import Evidence
from selfgraph._serde import to_iso


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}

URI = 'bolt://127.0.0.1:27687'
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/node2-token').read().strip()
NS = 'quest-facets-graph-v1'
CKPT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl'
QUEST_ZIP = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip'
STATE = '/tmp/reconcile-state.json'
LEDGER = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/facet-graph-reconcile.jsonl'
BATCH = int(sys.argv[1]) if len(sys.argv) > 1 else 200

CREATED = datetime(2026, 12, 12, tzinfo=timezone.utc)


async def doc_keyset(store, doc_eid):
    rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                   to_id=doc_eid, current_only=True, limit=500)
    return {r['from_id'] for r in rows}


async def write_missing(store, doc_idx, keys_missing, spans, created):
    """Upsert facet entities, HAS_FACET edges and evidence for missing keys of one doc."""
    text = spans['text']
    title = spans['title']
    extr = {k: (fs, fe) for k, fs, fe in extract_facets(title, text, version=9)}
    sid = f'quest-doc-{doc_idx}'
    textn = normalize_source_text(text)
    sv = source_version_id(sid, content_hash(textn.encode()))
    doc_eid = entity_id('Document', str(doc_idx))
    entities, relations, evrows = {}, [], []
    for key in keys_missing:
        facet_eid = entity_id('Facet', key)
        entities[facet_eid] = (facet_eid, strip_nulls(encode_entity_props(
            ns=NS, id=facet_eid, type='Facet', name=key, aliases=[], external_ids={},
            properties={}, source_count=1, created_at=created, updated_at=created)))
        rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
        relations.append(('HAS_FACET', facet_eid, doc_eid, strip_nulls(encode_relation_props(
            ns=NS, id=rid, revision=1, properties={}, event_time=None, created_at=created,
            is_current=True, source_count=1))))
        if key not in extr:
            raise KeyError(f'extraction does not produce export key {key} for doc {doc_idx}; refusing to write unverifiable evidence')
        fs, fe = extr[key]
        quote = text[fs:fe]
        if not (0 <= fs < fe <= len(text)) or not quote:
            raise ValueError(f'invalid extraction span for {key} doc {doc_idx}')
        ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote,
                      start_offset=fs, end_offset=fe)
        evi = evidence_id(rid, sid, sv, None, quote, fs, fe)
        evrows.append((evi, strip_nulls(encode_evidence_props(ns=NS, id=evi, target_id=rid, evidence=ev)
                                        | {'created_at': to_iso(created)})))
    async with store.transaction():
        if entities:
            await store.upsert_new_nodes(NS, L_ENTITY, list(entities.values()), extra_label='Facet')
        if evrows:
            await store.upsert_new_nodes(NS, L_EVIDENCE, evrows)
        if relations:
            await store.create_edges(NS, L_ENTITY, L_ENTITY, relations)


async def delete_extra(store, doc_eid, extra_fids):
    for fid in extra_fids:
        rid = relation_id(fid, 'HAS_FACET', doc_eid)
        await store.delete_edges(NS, rid)
        await store.delete_nodes_by(NS, L_EVIDENCE, equals={'target_id': rid})


async def main():
    started = time.perf_counter()
    rows = [json.loads(l) for l in open(CKPT)]
    import zipfile
    quest_docs = {}
    z = zipfile.ZipFile(QUEST_ZIP)
    with z.open('tmp/documents.jsonl') as f:
        for i, line in enumerate(f):
            quest_docs[i] = json.loads(line)
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    done = 0
    try:
        done = json.load(open(STATE))['done']
    except Exception:
        pass
    out = open(LEDGER, 'a')
    stats = {'docs_scanned': 0, 'exact_already': 0, 'docs_mutated': 0, 'edges_added': 0,
             'edges_deleted': 0, 'evidence_deleted': 0, 'failed_docs': []}
    n = done
    total = len(rows)
    sem = asyncio.Semaphore(24)

    async def reconcile_one(r):
        doc_eid = entity_id('Document', str(r['idx']))
        async with sem:
            for attempt in range(3):
                try:
                    persisted = await doc_keyset(store, doc_eid)
                    break
                except Exception:
                    if attempt == 2:
                        return ('error', r['idx'], 'read-failed')
                    await asyncio.sleep(0.5 * (attempt + 1))
        target = {entity_id('Facet', k) for k in r['facets']}
        missing = target - persisted
        extra = persisted - target
        if not missing and not extra:
            return ('exact', r['idx'], None)
        try:
            if missing:
                qd = quest_docs.get(r['idx'])
                if qd is None:
                    return ('error', r['idx'], 'source-doc-missing')
                keys_missing = sorted(k for k in r['facets'] if entity_id('Facet', k) in missing)
                await write_missing(store, r['idx'], keys_missing,
                                    {'title': qd['title'], 'text': qd['text']}, CREATED)
            if extra:
                await delete_extra(store, doc_eid, extra)
            persisted2 = await doc_keyset(store, doc_eid)
            if persisted2 != target:
                return ('error', r['idx'], 'post-verify-mismatch')
            return ('mutated', r['idx'], {'added': len(missing), 'deleted': len(extra)})
        except Exception as e:
            return ('error', r['idx'], str(e)[:120])

    while n < total:
        batch = rows[n:n + BATCH]
        # phase 1: concurrent reads
        async def read_one(r):
            doc_eid = entity_id('Document', str(r['idx']))
            async with sem:
                for attempt in range(3):
                    try:
                        return r['idx'], await doc_keyset(store, doc_eid), None
                    except Exception:
                        if attempt == 2:
                            return r['idx'], None, 'read-failed'
                        await asyncio.sleep(0.5 * (attempt + 1))
        reads = await asyncio.gather(*[read_one(r) for r in batch])
        # phase 2: diffs + mutation plan
        adds_entities, adds_evrows, adds_relations, deletes = {}, [], [], []
        plan = []
        for r, (idx, persisted, err) in zip(batch, reads):
            if err:
                plan.append(('error', idx, err))
                continue
            target = {entity_id('Facet', k) for k in r['facets']}
            missing = target - persisted
            extra = persisted - target
            if not missing and not extra:
                plan.append(('exact', idx, None))
                continue
            doc_eid = entity_id('Document', str(idx))
            if missing:
                qd = quest_docs.get(idx)
                if qd is None:
                    plan.append(('error', idx, 'source-doc-missing'))
                    continue
                extr = {k: (fs, fe) for k, fs, fe in extract_facets(qd['title'], qd['text'], version=9)}
                sid = f'quest-doc-{idx}'
                textn = normalize_source_text(qd['text'])
                sv = source_version_id(sid, content_hash(textn.encode()))
                for key in sorted(k for k in r['facets'] if entity_id('Facet', k) in missing):
                    facet_eid = entity_id('Facet', key)
                    adds_entities[facet_eid] = (facet_eid, strip_nulls(encode_entity_props(
                        ns=NS, id=facet_eid, type='Facet', name=key, aliases=[], external_ids={},
                        properties={}, source_count=1, created_at=CREATED, updated_at=CREATED)))
                    rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
                    adds_relations.append(('HAS_FACET', facet_eid, doc_eid, strip_nulls(encode_relation_props(
                        ns=NS, id=rid, revision=1, properties={}, event_time=None, created_at=CREATED,
                        is_current=True, source_count=1))))
                    if key not in extr:
                        raise KeyError(f'extraction does not produce export key {key} for doc {idx}; refusing to write unverifiable evidence')
                    fs, fe = extr[key]
                    quote = qd['text'][fs:fe]
                    if not (0 <= fs < fe <= len(qd['text'])) or not quote:
                        raise ValueError(f'invalid extraction span for {key} doc {idx}')
                    ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote,
                                  start_offset=fs, end_offset=fe)
                    evi = evidence_id(rid, sid, sv, None, quote, fs, fe)
                    adds_evrows.append((evi, strip_nulls(encode_evidence_props(ns=NS, id=evi, target_id=rid, evidence=ev)
                                                         | {'created_at': to_iso(CREATED)})))
            for fid in extra:
                rid = relation_id(fid, 'HAS_FACET', doc_eid)
                deletes.append((rid, idx))
            plan.append(('mutated', idx, {'added': len(missing), 'deleted': len(extra)}))
        # phase 3: one write transaction for the whole batch
        try:
            async with store.transaction():
                if adds_entities:
                    await store.upsert_new_nodes(NS, L_ENTITY, list(adds_entities.values()), extra_label='Facet')
                if adds_evrows:
                    await store.upsert_new_nodes(NS, L_EVIDENCE, adds_evrows)
                if adds_relations:
                    await store.create_edges(NS, L_ENTITY, L_ENTITY, adds_relations)
                for rid, _idx in deletes:
                    await store.delete_edges(NS, rid)
                for rid in {rid for rid, _i in deletes}:
                    await store.delete_nodes_by(NS, L_EVIDENCE, equals={'target_id': rid})
        except Exception as e:
            for i, (st, idx, d) in enumerate(plan):
                if st == 'mutated':
                    plan[i] = ('error', idx, 'write-failed: ' + str(e)[:100])
        else:
            # phase 4: verify mutated docs concurrently, fail closed on mismatch
            async def verify_one(item):
                st, idx, d = item
                if st != 'mutated':
                    return item
                r = rows[idx] if idx < len(rows) and rows[idx]['idx'] == idx else next((x for x in batch if x['idx'] == idx), None)
                target = {entity_id('Facet', k) for k in r['facets']}
                doc_eid = entity_id('Document', str(idx))
                async with sem:
                    for attempt in range(3):
                        try:
                            persisted2 = await doc_keyset(store, doc_eid)
                            break
                        except Exception:
                            if attempt == 2:
                                return ('error', idx, 'verify-read-failed')
                            await asyncio.sleep(0.5 * (attempt + 1))
                if persisted2 != target:
                    return ('error', idx, 'post-verify-mismatch')
                return item
            plan = list(await asyncio.gather(*[verify_one(it) for it in plan]))
        for status, idx, detail in plan:
            stats['docs_scanned'] += 1
            if status == 'exact':
                stats['exact_already'] += 1
            elif status == 'mutated':
                stats['docs_mutated'] += 1
                stats['edges_added'] += detail['added']
                stats['edges_deleted'] += detail['deleted']
            else:
                stats['failed_docs'].append({'idx': idx, 'error': detail})
        n += len(batch)
        json.dump({'done': n}, open(STATE, 'w'))
        el = time.perf_counter() - started
        line = {'through': n - 1, **{k: v for k, v in stats.items() if k != 'failed_docs'},
                'failed': len(stats['failed_docs']), 'rate': round(stats['docs_scanned'] / el, 1)}
        out.write(json.dumps(line) + '\n')
        out.flush()
        print(json.dumps(line), flush=True)
    final = {'FINAL': True, 'elapsed': round(time.perf_counter() - started, 1),
             **{k: v for k, v in stats.items() if k != 'failed_docs'},
             'failed': len(stats['failed_docs']), 'failed_docs': stats['failed_docs'][:50]}
    out.write(json.dumps(final) + '\n')
    out.close()
    print(json.dumps({k: v for k, v in final.items() if k != 'failed_docs'}), flush=True)
    if stats['failed_docs']:
        print('FAIL-CLOSED: mismatches present', flush=True)
        sys.exit(1)


asyncio.run(main())
