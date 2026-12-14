"""Ingest QUEST corpus as a facet graph: Document entities keyed by stable quest index,
shared Facet entities keyed by canonical facet key, Facet -[HAS_FACET]-> Document edges
with exact quote/offset evidence re-extracted deterministically at ingest time.
Facet rows are prepared in worker processes and written in input order through idempotent writes. Resumable. Honest throughput artifact.
"""
import asyncio, hashlib, json, sys, time, zipfile
from multiprocessing import Pool
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from witness_engine.quest.facets import extract_facets
from facet_identity import facet_entity_id, identity_mode
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph.models import Evidence
from selfgraph.ids import (source_node_id, source_version_id, content_hash, entity_id,
                           relation_id, evidence_id)
from selfgraph._serde import (L_SOURCE, L_SOURCE_VERSION, L_ENTITY, L_EVIDENCE, to_iso,
                              encode_entity_props, encode_relation_props, encode_evidence_props)

import os
URI = os.environ.get('WITNESS_BOLT_URI') or os.environ.get('HYDRADB_BOLT_URI', '')
TOKEN_FILE = os.environ.get('WITNESS_BOLT_TOKEN_FILE') or os.environ.get('HYDRADB_TOKEN_FILE', '')
TOKEN = os.environ.get('WITNESS_BOLT_TOKEN') or (open(TOKEN_FILE).read().strip() if TOKEN_FILE and os.path.exists(TOKEN_FILE) else '')
NS = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('QUEST_GRAPH_NAMESPACE', 'quest-facets-cold-repro-v1')
IDENTITY_MODE = identity_mode()
BATCH = int(os.environ.get('QUEST_GRAPH_BATCH', '400'))
CONCURRENCY = int(os.environ.get('QUEST_GRAPH_CONCURRENCY', '4'))
PREP_WORKERS = int(os.environ.get('QUEST_GRAPH_PREP_WORKERS', '16'))
LIMIT = int(os.environ.get('QUEST_GRAPH_LIMIT', '0'))  # 0 means full corpus; positive values are smoke runs only
IDX_FILE = os.environ.get('QUEST_GRAPH_IDX_FILE', '')
SELECTED_IDXS = set(json.loads(open(IDX_FILE).read())) if IDX_FILE else None
BENCH_ROOT = Path(__file__).resolve().parents[1]
OUTDIR = Path(os.environ.get('QUEST_GRAPH_OUTDIR', str(BENCH_ROOT / 'benchmark-out' / 'quest')))
OUTDIR.mkdir(parents=True, exist_ok=True)
STATE = os.environ.get('QUEST_GRAPH_STATE', str(OUTDIR / f'facet-graph-{NS}.state.json'))
OUT = os.environ.get('QUEST_GRAPH_LOG', str(OUTDIR / f'facet-graph-{NS}.jsonl'))
DOCUMENTS_ZIP = os.environ.get('QUEST_DOCUMENTS_ZIP', str(BENCH_ROOT.parent / 'data' / 'quest' / 'documents.zip'))


def normalize_source_text(text):
    # Public selfgraph 0.3.0 does not export the unreleased helper used by the
    # original machine-local script. This harness canonicalizes to NFC so
    # content hashes, extraction offsets, and quotes share one explicit text
    # surface; only one QUEST input row differs from its raw form under NFC.
    import unicodedata
    return unicodedata.normalize('NFC', text)


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}


def prepare_ingest_rows(rows):
    entities, relations, evidence, sources, versions = {}, {}, {}, [], []
    for n, o in rows:
        sid = f'quest-doc-{n}'
        text = normalize_source_text(o['text'])
        sv = source_version_id(sid, content_hash(text.encode()))
        srcnode = source_node_id(sid)
        sources.append((srcnode, {'id': srcnode, 'ns': NS, 'source_id': sid}))
        versions.append((sv, {'id': sv, 'ns': NS, 'source_id': sid, 'media_type': 'text/plain',
                              'metadata_json': json.dumps({'title': o['title']}, sort_keys=True),
                              'extraction_fingerprint': 'quest-facets-iter6'}))
        doc_eid = entity_id('Document', str(n))
        entities.setdefault(doc_eid, {'type': 'Document', 'name': o['title'], 'properties': {'quest_idx': n}, 'sources': set()})['sources'].add(sid)
        evid = evidence_id(doc_eid, sid, sv, None, None, None, None)
        evidence[evid] = (doc_eid, Evidence(source_id=sid, source_version=sv, chunk_id=None))
        seen_keys = set()
        for key, fstart, fend in extract_facets(o['title'], text):
            if key in seen_keys:
                continue
            seen_keys.add(key)
            facet_eid = facet_entity_id(key, IDENTITY_MODE)
            entities.setdefault(facet_eid, {'type': 'Facet', 'name': key, 'properties': {'raw_key': key, 'identity_mode': IDENTITY_MODE}, 'sources': set()})['sources'].add(sid)
            rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
            relations.setdefault(rid, {'from': facet_eid, 'type': 'HAS_FACET', 'to': doc_eid, 'sources': set()})['sources'].add(sid)
            quote = text[fstart:fend] if 0 <= fstart < fend <= len(text) else key.split(':', 1)[-1]
            ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote,
                          start_offset=fstart, end_offset=fend)
            evi = evidence_id(rid, sid, sv, None, quote, fstart, fend)
            evidence[evi] = (rid, ev)
    return len(rows), entities, relations, evidence, sources, versions


async def write_prepared_batch(store, prepared, created):
    _, entities, relations, evidence, sources, versions = prepared
    async with store.transaction():
        await store.upsert_new_nodes(NS, L_SOURCE, sources)
        for sv, row in versions:
            row['created_at'] = to_iso(created)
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

async def ingest_batch_retry(store, prepared, created):
    for attempt in range(4):
        try:
            return await write_prepared_batch(store, prepared, created)
        except Exception:
            if attempt == 3:
                raise
            await asyncio.sleep(2 * (attempt + 1))


async def main():
    started = time.perf_counter()
    if not URI or not TOKEN:
        raise SystemExit('HydraDB endpoint required: set WITNESS_BOLT_URI and WITNESS_BOLT_TOKEN or WITNESS_BOLT_TOKEN_FILE')
    done = 0
    try:
        done = json.load(open(STATE))['done']
    except Exception:
        pass
    out = open(OUT, 'a')
    inflight = []

    async def finish_oldest():
        nonlocal done
        nrows, task = inflight.pop(0)
        ne, nr, nev = await task
        done += nrows
        out.write(json.dumps({'batch': done // BATCH, 'first': done - nrows, 'docs': nrows,
                              'entities': ne, 'relations': nr, 'evidence': nev}) + '\n')
        out.flush()
        json.dump({'done': done}, open(STATE, 'w'))

    def queue_batch(prepared):
        task = asyncio.create_task(ingest_batch_retry(store, prepared, datetime.now(timezone.utc)))
        inflight.append((prepared[0], task))

    def input_batches(start_done):
        rows = []
        selected_position = 0
        with zipfile.ZipFile(DOCUMENTS_ZIP) as z:
            with z.open('tmp/documents.jsonl') as f:
                for i, line in enumerate(f):
                    if SELECTED_IDXS is not None:
                        if i not in SELECTED_IDXS:
                            continue
                        selected_position += 1
                        if selected_position <= start_done:
                            continue
                    else:
                        if LIMIT and i >= LIMIT:
                            break
                        if i < start_done:
                            continue
                    rows.append((i, json.loads(line)))
                    if len(rows) >= BATCH:
                        yield rows
                        rows = []
                if rows:
                    yield rows

    with Pool(PREP_WORKERS) as pool:
        prepared_iter = pool.imap(prepare_ingest_rows, input_batches(done), chunksize=1)
        store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
        await store.initialize()
        sentinel = object()
        while True:
            prepared = await asyncio.to_thread(next, prepared_iter, sentinel)
            if prepared is sentinel:
                break
            queue_batch(prepared)
            if len(inflight) >= CONCURRENCY:
                await finish_oldest()
        while inflight:
            await finish_oldest()
    out.write(json.dumps({'done_total': done, 'elapsed': time.perf_counter() - started}) + '\n')
    out.close()
    manifest = {'namespace': NS, 'identity_mode': IDENTITY_MODE, 'selected_idx_count': len(SELECTED_IDXS) if SELECTED_IDXS is not None else None, 'documents_zip': DOCUMENTS_ZIP, 'documents_zip_sha256': hashlib.sha256(open(DOCUMENTS_ZIP, 'rb').read()).hexdigest(), 'docs_written': done, 'limit': LIMIT or None, 'full_corpus': not bool(LIMIT) and SELECTED_IDXS is None, 'elapsed_seconds': round(time.perf_counter() - started, 3), 'state': STATE, 'log': OUT, 'write_concurrency': CONCURRENCY, 'schema_version': 'quest-facet-graph-bootstrap-v1'}
    (OUTDIR / f'facet-graph-{NS}.manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    print(json.dumps(manifest, sort_keys=True))
    await store.close()

asyncio.run(main())
