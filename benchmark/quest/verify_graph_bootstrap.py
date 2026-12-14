#!/usr/bin/env python3
"""Streaming full-corpus verifier for a bootstrapped QUEST facet graph.

Verifies endpoint edge sets, exact stored facet identity (`name`/`raw_key`), and
optionally deterministic quote/offset evidence nodes.  Store reads are batched
per input slice rather than per evidence row, making full 325,505-row evidence
verification practical.  Emits stable digests of input-row bytes and expected
evidence quotes so byte/quote identity is not reduced to endpoint-ID counting.
"""
import argparse
import asyncio
import hashlib
import json
import os
import sys
import unicodedata
import zipfile
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from witness_engine.quest.facets import extract_facets  # noqa: E402
from facet_identity import facet_entity_id, identity_mode  # noqa: E402
from selfgraph.ids import entity_id, relation_id, evidence_id, source_version_id, content_hash  # noqa: E402
from selfgraph.stores.hydradb import HydraDBStore  # noqa: E402
from selfgraph._serde import L_ENTITY, L_EVIDENCE  # noqa: E402


def norm_text(text):
    return unicodedata.normalize('NFC', text)


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def export_rows(path, limit, selected=None):
    with open(path, encoding='utf-8') as f:
        for line in f:
            row = json.loads(line)
            if row['idx'] < limit and (selected is None or row['idx'] in selected):
                yield row


def source_rows(zip_path, limit, selected=None):
    with zipfile.ZipFile(zip_path) as z:
        with z.open('tmp/documents.jsonl') as f:
            for idx, line in enumerate(f):
                if idx >= limit:
                    break
                if selected is None or idx in selected:
                    yield idx, hashlib.sha256(line).hexdigest(), json.loads(line)


def batched_rows(export_path, zip_path, limit, batch_size, selected=None):
    src_iter = source_rows(zip_path, limit, selected) if zip_path else None
    batch = []
    for row in export_rows(export_path, limit, selected):
        src_item = next(src_iter) if src_iter is not None else None
        batch.append((row, src_item))
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def chunks(items, n):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def prepare_batch(task):
    batch, mode, verify_evidence = task
    infos = []
    all_doc_ids = []
    all_evidence_checks = []
    batch_row_results = []
    source_errors = []
    expected_edge_count = 0

    for row, src_item in batch:
        idx = row['idx']
        src = None
        if src_item is not None:
            src_idx, raw_line_sha256, src = src_item
            if src_idx != idx:
                source_errors.append({'idx': idx, 'source_idx': src_idx, 'error': 'export/source row order mismatch'})
        text = norm_text(src['text']) if src is not None else ''
        raw_text_bytes = src['text'].encode('utf-8') if src is not None else b''
        extracted = []
        if src is not None:
            seen_extracted = set()
            for key, fstart, fend in extract_facets(src['title'], text):
                if key not in seen_extracted:
                    seen_extracted.add(key)
                    extracted.append((key, fstart, fend))
        doc_eid = entity_id('Document', str(idx))
        all_doc_ids.append(doc_eid)
        want = {facet_entity_id(k, mode) for k in row['facets']}
        expected_edge_count += len(row['facets'])
        checks = []
        row_quotes = []
        if verify_evidence and src is not None:
            sid = f'quest-doc-{idx}'
            sv = source_version_id(sid, content_hash(text.encode()))
            for key, fstart, fend in extracted:
                facet_eid = facet_entity_id(key, mode)
                rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
                quote = text[fstart:fend] if 0 <= fstart < fend <= len(text) else key.split(':', 1)[-1]
                evid = evidence_id(rid, sid, sv, None, quote, fstart, fend)
                rec = {'idx': idx, 'key': key, 'evidence_id': evid, 'rid': rid, 'quote': quote, 'start': fstart, 'end': fend}
                checks.append(rec)
                all_evidence_checks.append(rec)
                row_quotes.append({'key': key, 'quote_sha256': sha_bytes(quote.encode('utf-8')), 'start': fstart, 'end': fend})
        infos.append({'row': row, 'doc_eid': doc_eid, 'want': want, 'checks': checks})
        row_record = {
            'idx': idx,
            'export_sha256': sha_bytes(canon(row)),
            'source_line_sha256': raw_line_sha256,
            'title_sha256': sha_bytes(src['title'].encode('utf-8')) if src is not None else None,
            'raw_text_sha256': sha_bytes(raw_text_bytes),
            'nfc_text_sha256': sha_bytes(text.encode('utf-8')),
            'raw_text_utf8_length': len(raw_text_bytes),
            'quotes': row_quotes,
        }
        batch_row_results.append((sha_bytes(canon(row_record)), row_quotes))

    return {'infos': infos, 'all_doc_ids': all_doc_ids, 'all_evidence_checks': all_evidence_checks,
            'batch_row_results': batch_row_results, 'source_errors': source_errors,
            'expected_edge_count': expected_edge_count, 'docs': len(batch)}


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--export', required=True)
    ap.add_argument('--namespace', default=os.environ.get('QUEST_GRAPH_NAMESPACE', 'quest-facets-smoke-v1'))
    ap.add_argument('--limit', type=int, default=int(os.environ.get('QUEST_GRAPH_LIMIT', '25')))
    ap.add_argument('--out', default=None)
    ap.add_argument('--documents-zip', default=os.environ.get('QUEST_DOCUMENTS_ZIP', ''))
    ap.add_argument('--verify-evidence', action='store_true')
    ap.add_argument('--idx-file', default=os.environ.get('QUEST_GRAPH_IDX_FILE', ''))
    args = ap.parse_args()
    uri = os.environ.get('WITNESS_BOLT_URI') or os.environ.get('HYDRADB_BOLT_URI', '')
    token_file = os.environ.get('WITNESS_BOLT_TOKEN_FILE') or os.environ.get('HYDRADB_TOKEN_FILE', '')
    token = os.environ.get('WITNESS_BOLT_TOKEN') or (open(token_file).read().strip() if token_file and os.path.exists(token_file) else '')
    if not uri or not token:
        raise SystemExit('HydraDB endpoint required: set WITNESS_BOLT_URI and WITNESS_BOLT_TOKEN or WITNESS_BOLT_TOKEN_FILE')
    if args.verify_evidence and not args.documents_zip:
        raise SystemExit('--verify-evidence requires --documents-zip')

    selected = set(json.loads(open(args.idx_file).read())) if args.idx_file else None
    mode = identity_mode()
    batch_size = int(os.environ.get('QUEST_GRAPH_VERIFY_BATCH', '1000'))
    fetch_chunk = int(os.environ.get('QUEST_GRAPH_VERIFY_FETCH_CHUNK', '500'))
    fetch_concurrency = int(os.environ.get('QUEST_GRAPH_VERIFY_FETCH_CONCURRENCY', '8'))

    async def fetch_nodes_parallel(label, ids):
        parts = [part for part in chunks(ids, fetch_chunk) if part]
        sem = asyncio.Semaphore(fetch_concurrency)

        async def one(part):
            async with sem:
                return await store.match_nodes(args.namespace, label, any_of={'id': part}, limit=len(part))

        out = {}
        for rows in await asyncio.gather(*(one(part) for part in parts)):
            out.update({r['id']: r for r in rows})
        return out

    errors = []
    evidence_errors = []
    identity_errors = []
    source_errors = []
    edge_count = 0
    expected_edge_count = 0
    evidence_count = 0
    docs_checked = 0
    facet_nodes_checked = 0
    input_digest = hashlib.sha256()
    quote_digest = hashlib.sha256()
    facet_cache = {}
    identity_collision_pairs = set()
    identity_collision_endpoints = set()

    prep_batch_size = int(os.environ.get('QUEST_GRAPH_VERIFY_PREP_BATCH', '100'))
    raw_batches = list(batched_rows(args.export, args.documents_zip, args.limit, prep_batch_size, selected))
    workers = min(int(os.environ.get('QUEST_GRAPH_VERIFY_WORKERS', '16')), os.cpu_count() or 1)
    with Pool(workers) as pool:
        prepared_flat = pool.map(prepare_batch, [(b, mode, args.verify_evidence) for b in raw_batches])
    del raw_batches

    prepared_batches = []
    cur = None
    for part in prepared_flat:
        if cur is None:
            cur = {'infos': [], 'all_doc_ids': [], 'all_evidence_checks': [], 'batch_row_results': [],
                   'source_errors': [], 'expected_edge_count': 0, 'docs': 0}
        for key in ('infos', 'all_doc_ids', 'all_evidence_checks', 'batch_row_results', 'source_errors'):
            cur[key].extend(part[key])
        cur['expected_edge_count'] += part['expected_edge_count']
        cur['docs'] += part['docs']
        if cur['docs'] >= batch_size:
            prepared_batches.append(cur)
            cur = None
    if cur is not None:
        prepared_batches.append(cur)
    del prepared_flat

    store = HydraDBStore(uri, auth=('neo4j', token), database='default')
    await store.initialize()

    # Collision metadata is assigned in input order before any concurrent store
    # reads. This preserves canonical collision provenance while allowing slices
    # to be read concurrently; lossless mode should produce no such collisions.
    for prep in prepared_batches:
        new_facet_ids = []
        expected_facet_key = {}
        for info in prep['infos']:
            for key in dict.fromkeys(info['row']['facets']):
                fid = facet_entity_id(key, mode)
                prior = facet_cache.get(fid)
                if prior is not None:
                    if prior != key:
                        pair = (fid, prior, key)
                        identity_collision_endpoints.add(fid)
                        if pair not in identity_collision_pairs:
                            identity_collision_pairs.add(pair)
                            identity_errors.append({'facet_id': fid, 'first_verified_key': prior, 'incoming_key': key, 'error': 'endpoint id collision', 'class': 'endpoint_collision'})
                    continue
                facet_cache[fid] = key
                expected_facet_key[fid] = key
                new_facet_ids.append(fid)
        prep['new_facet_ids'] = new_facet_ids
        prep['expected_facet_key'] = expected_facet_key

    async def read_slice(prep):
        all_doc_ids = prep['all_doc_ids']
        edge_task = asyncio.create_task(store.match_edges(
            args.namespace, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
            to_in=all_doc_ids, current_only=True, limit=max(1000, len(all_doc_ids) * 100)))
        facet_task = asyncio.create_task(fetch_nodes_parallel(L_ENTITY, prep['new_facet_ids']))
        evidence_ids = list(dict.fromkeys(c['evidence_id'] for c in prep['all_evidence_checks'])) if args.verify_evidence else []
        evidence_task = asyncio.create_task(fetch_nodes_parallel(L_EVIDENCE, evidence_ids)) if args.verify_evidence else None
        edge_rows = await edge_task
        facet_nodes = await facet_task
        evidence_nodes = await evidence_task if evidence_task is not None else {}
        return edge_rows, facet_nodes, evidence_nodes

    def process_slice(prep, edge_rows, facet_nodes, evidence_nodes):
        nonlocal edge_count, expected_edge_count, evidence_count, docs_checked, facet_nodes_checked
        infos = prep['infos']
        all_doc_ids = prep['all_doc_ids']
        all_evidence_checks = prep['all_evidence_checks']
        batch_row_results = prep['batch_row_results']
        expected_edge_count += prep['expected_edge_count']

        got_by_doc = {d: set() for d in all_doc_ids}
        for edge in edge_rows:
            if edge.get('to_id') in got_by_doc:
                got_by_doc[edge['to_id']].add(edge.get('from_id'))
        for info in infos:
            idx = info['row']['idx']
            got = got_by_doc.get(info['doc_eid'], set())
            edge_count += len(got)
            want = info['want']
            if got != want:
                errors.append({'idx': idx, 'missing_count': len(want - got), 'extra_count': len(got - want)})

        for fid in prep['new_facet_ids']:
            key = prep['expected_facet_key'][fid]
            node = facet_nodes.get(fid)
            bad = None
            if node is None:
                bad = 'missing facet entity node'
            else:
                try:
                    props = json.loads(node.get('properties_json') or '{}')
                except json.JSONDecodeError:
                    props = {}
                if node.get('name') != key or props.get('raw_key') != key or props.get('identity_mode') != mode:
                    bad = 'facet raw identity mismatch'
            facet_nodes_checked += 1
            if bad:
                identity_errors.append({'facet_id': fid, 'key': key, 'error': bad, 'class': 'facet_node_identity'})

        if args.verify_evidence:
            for check in all_evidence_checks:
                node = evidence_nodes.get(check['evidence_id'])
                bad = None
                if node is None:
                    bad = 'missing evidence node'
                elif (node.get('target_id') != check['rid'] or node.get('quote') != check['quote'] or
                      node.get('start_offset') != check['start'] or node.get('end_offset') != check['end']):
                    bad = 'evidence property mismatch'
                evidence_count += 1
                if bad:
                    evidence_errors.append({'idx': check['idx'], 'key': check['key'], 'evidence_id': check['evidence_id'], 'error': bad})

        for row_digest, row_quotes in batch_row_results:
            input_digest.update(row_digest.encode('ascii') + b'\n')
            for q in row_quotes:
                quote_digest.update(canon(q) + b'\n')
        docs_checked += prep['docs']
        if docs_checked % 5000 < batch_size:
            print(json.dumps({'progress_docs': docs_checked, 'edges': edge_count, 'evidence': evidence_count}), flush=True)

    slice_concurrency = int(os.environ.get('QUEST_GRAPH_VERIFY_SLICE_CONCURRENCY', '4'))
    inflight = []
    for prep in prepared_batches:
        inflight.append((prep, asyncio.create_task(read_slice(prep))))
        if len(inflight) >= slice_concurrency:
            done_prep, task = inflight.pop(0)
            edge_rows, facet_nodes, evidence_nodes = await task
            process_slice(done_prep, edge_rows, facet_nodes, evidence_nodes)
    while inflight:
        done_prep, task = inflight.pop(0)
        edge_rows, facet_nodes, evidence_nodes = await task
        process_slice(done_prep, edge_rows, facet_nodes, evidence_nodes)

    errors.sort(key=lambda x: x['idx'])
    evidence_errors.sort(key=lambda x: (x['idx'], x.get('evidence_id', '')))
    identity_errors.sort(key=lambda x: (x.get('facet_id', ''), x.get('key', ''), x.get('incoming_key', '')))
    result = {
        'schema_version': 'quest-facet-graph-bootstrap-verify-v2',
        'namespace': args.namespace,
        'identity_mode': mode,
        'selected_idx_count': len(selected) if selected is not None else None,
        'docs_checked': docs_checked,
        'canonical_edges_checked': edge_count,
        'raw_facet_edges_expected': expected_edge_count,
        'facet_nodes_checked': facet_nodes_checked,
        'unique_endpoint_ids_seen': len(facet_cache),
        'errors': errors[:20],
        'error_count': len(errors),
        'identity_errors': identity_errors[:20],
        'identity_error_count': len(identity_errors),
        'identity_collision_endpoint_count': len(identity_collision_endpoints),
        'identity_collision_pair_count': len(identity_collision_pairs),
        'identity_collision_error_count': sum(1 for e in identity_errors if e.get('class') == 'endpoint_collision'),
        'identity_node_error_count': sum(1 for e in identity_errors if e.get('class') == 'facet_node_identity'),
        'source_errors': source_errors[:20],
        'source_error_count': len(source_errors),
        'evidence_checked': evidence_count,
        'evidence_errors': evidence_errors[:20],
        'evidence_error_count': len(evidence_errors),
        'input_row_byte_digest_sha256': input_digest.hexdigest(),
        'expected_evidence_quote_digest_sha256': quote_digest.hexdigest() if args.verify_evidence else None,
        'ok': not errors and not evidence_errors and not identity_errors and not source_errors and docs_checked == (len(selected) if selected is not None else min(args.limit, 325505)),
    }
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps(result, indent=2, sort_keys=True))
    await store.close()
    if not result['ok']:
        raise SystemExit(2)


asyncio.run(main())
