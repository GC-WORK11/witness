"""Graph-side selective saved-answer repair vs rerun-all, driven by the frozen shared workload.

Workload contract (JSON):
  plans: [{query_id, pos: [facet keys], neg: [facet keys], residuals: [words]}]
  corpus_slice: [{idx, keys: [initial keyset]}]  (real QUEST docs)
  mutations: [{seq, doc_idx, add: [keys], remove: [keys], proof_only: [{key, quote, start, end}]}]
  expected: {stage_hashes: {seq: {query_id: sha256-of-sorted-membership}}}  (optional cross-check)

Measures per mutation stage: selective invalidation cost (dirty queries only) vs full rerun-all cost,
exact answer/proof equality between maintained and reran, cases where invalidation loses recorded as-is.
"""
import os
import asyncio, json, sys, time, zipfile, hashlib, re
from datetime import datetime, timezone

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.quest.facets import extract_facets
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import (L_ENTITY, L_EVIDENCE, to_iso,
                              encode_entity_props, encode_evidence_props, encode_relation_props)
from selfgraph.ids import (source_version_id, content_hash, entity_id,
                           relation_id, evidence_id, normalize_source_text)
from selfgraph.models import Evidence

URI = 'bolt://127.0.0.1:17687'
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip()
CREATED = datetime(2026, 12, 13, tzinfo=timezone.utc)
WORKLOAD = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/sa-workload.json'
NS = sys.argv[2] if len(sys.argv) > 2 else 'sa-repair-v1'
REPORT = sys.argv[3] if len(sys.argv) > 3 else os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/sa-repair-graph-report.json'


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}


async def write_key(store, idx, key, title, text, extr):
    doc_eid = entity_id('Document', str(idx))
    facet_eid = entity_id('Facet', key)
    rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
    sid = f'quest-doc-{idx}'
    textn = normalize_source_text(text)
    sv = source_version_id(sid, content_hash(textn.encode()))
    fs, fe = extr[key]
    quote = text[fs:fe]
    ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote, start_offset=fs, end_offset=fe)
    evi = evidence_id(rid, sid, sv, None, quote, fs, fe)
    async with store.transaction():
        await store.upsert_new_nodes(NS, L_ENTITY, [(facet_eid, strip_nulls(encode_entity_props(
            ns=NS, id=facet_eid, type='Facet', name=key, aliases=[], external_ids={},
            properties={}, source_count=1, created_at=CREATED, updated_at=CREATED)))], extra_label='Facet')
        await store.create_edges(NS, L_ENTITY, L_ENTITY, [('HAS_FACET', facet_eid, doc_eid,
                                                           strip_nulls(encode_relation_props(ns=NS, id=rid, revision=1, properties={},
                                                                                             event_time=None, created_at=CREATED,
                                                                                             is_current=True, source_count=1)))])
        await store.upsert_new_nodes(NS, L_EVIDENCE, [(evi, strip_nulls(encode_evidence_props(
            ns=NS, id=evi, target_id=rid, evidence=ev) | {'created_at': to_iso(CREATED)}))])
    return evi


async def remove_key(store, idx, key):
    doc_eid = entity_id('Document', str(idx))
    rid = relation_id(entity_id('Facet', key), 'HAS_FACET', doc_eid)
    async with store.transaction():
        await store.delete_edges(NS, rid)
        await store.delete_nodes_by(NS, L_EVIDENCE, equals={'target_id': rid})


async def keyset(store, doc_eid):
    rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                   to_id=doc_eid, current_only=True, limit=500)
    return {r['from_id'] for r in rows}


FID2KEY = {}


def satisfied(ks_strings, q):
    fv = ' '.join(sorted(ks_strings))
    for k in q['pos']:
        if k not in ks_strings:
            return False
    for w in q.get('residuals') or []:
        if not re.search(r"\b" + re.escape(w) + r"\b", fv):
            return False
    for k in q['neg']:
        if k in ks_strings:
            return False
    return True


async def eval_query_graph(store, q, candidate_idxs, doc_texts):
    """Evaluate one plan over the graph: candidates seeded by first pos key, verified per-doc."""
    pos = sorted(q['pos'])
    if not pos:
        return [], {}
    rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                   from_id=entity_id('Facet', pos[0]), current_only=True, limit=20000)
    cands = [r['to_id'] for r in rows]
    out, proofs = [], {}
    for doc in cands:
        ks = await keyset(store, doc)
        ks_strings = {FID2KEY.get(f, f[len('facet:'):]) for f in ks}
        if satisfied(ks_strings, q):
            di = int(doc[len('document:'):])
            out.append(di)
            tuples = []
            for k in pos:
                rid = relation_id(entity_id('Facet', k), 'HAS_FACET', doc)
                evs = await store.match_nodes(NS, L_EVIDENCE, equals={'target_id': rid}, limit=25)
                for e0 in sorted(evs, key=lambda x: x.get('id') or ''):
                    tuples.append({'key': k, 'evidence_id': e0.get('id'), 'quote': e0.get('quote'),
                                   'start': e0.get('start_offset'), 'end': e0.get('end_offset'),
                                   'source_id': e0.get('source_id'), 'source_version': e0.get('source_version')})
            proofs[di] = tuples
    return sorted(out), proofs


async def main():
    t0 = time.perf_counter()
    wl = json.load(open(WORKLOAD))
    plans = wl['plans']
    corpus = wl['corpus_slice']
    mutations = wl['mutations']
    report = {'workload': WORKLOAD, 'namespace': NS, 'stages': [], 'negative_results': []}
    for c in corpus:
        for k in c['keys']:
            FID2KEY[entity_id('Facet', k)] = k

    z = zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip')
    texts, titles = {}, {}
    want = {c['idx'] for c in corpus}
    with z.open('tmp/documents.jsonl') as f:
        for i, line in enumerate(f):
            if i in want:
                o = json.loads(line)
                texts[i], titles[i] = o['text'], o['title']
            if i > max(want):
                break

    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()

    # ingest initial corpus slice
    t = time.perf_counter()
    extrs = {}
    for c in corpus:
        idx = c['idx']
        extrs[idx] = {k: (fs, fe) for k, fs, fe in extract_facets(titles[idx], texts[idx], version=9)}
        doc_eid = entity_id('Document', str(idx))
        await store.upsert_new_nodes(NS, L_ENTITY, [(doc_eid, strip_nulls(encode_entity_props(
            ns=NS, id=doc_eid, type='Document', name=titles[idx], aliases=[], external_ids={},
            properties={'quest_idx': idx}, source_count=1, created_at=CREATED, updated_at=CREATED)))])
        for key in c['keys']:
            if key not in extrs[idx]:
                continue
            await write_key(store, idx, key, titles[idx], texts[idx], extrs[idx])
    report['ingest_seconds'] = round(time.perf_counter() - t, 2)
    print('corpus ingested', report['ingest_seconds'], flush=True)

    idxs = sorted(c['idx'] for c in corpus)

    async def full_rerun():
        t = time.perf_counter()
        res = {}
        for q in plans:
            out, proofs = await eval_query_graph(store, q, idxs, texts)
            res[q['query_id']] = {'answers': out, 'proofs': proofs}
        return res, time.perf_counter() - t

    # key dependency index for invalidation
    key2q = {}
    for q in plans:
        for k in set(q['pos']) | set(q['neg']):
            key2q.setdefault(k, set()).add(q['query_id'])

    base, secs = await full_rerun()
    cache = dict(base)
    report['initial_rerun_all_seconds'] = round(secs, 3)
    print('initial eval done', round(secs, 2), flush=True)

    for mut in mutations:
        seq = mut['seq']
        # apply mutation to graph
        tm = time.perf_counter()
        idx = mut['doc_idx']
        for key in mut.get('add') or []:
            if key in extrs.get(idx, {}):
                await write_key(store, idx, key, titles[idx], texts[idx], extrs[idx])
        for key in mut.get('remove') or []:
            await remove_key(store, idx, key)
        for po in mut.get('proof_only') or []:
            # replace evidence tuple for an existing key with a supplied real span
            doc_eid = entity_id('Document', str(idx))
            fid = entity_id('Facet', po['key'])
            rid = relation_id(fid, 'HAS_FACET', doc_eid)
            sid = f'quest-doc-{idx}'
            textn = normalize_source_text(texts[idx])
            sv = source_version_id(sid, content_hash(textn.encode()))
            async with store.transaction():
                await store.delete_nodes_by(NS, L_EVIDENCE, equals={'target_id': rid})
            ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=po['quote'],
                          start_offset=po['start'], end_offset=po['end'])
            evi = evidence_id(rid, sid, sv, None, po['quote'], po['start'], po['end'])
            async with store.transaction():
                await store.upsert_new_nodes(NS, L_EVIDENCE, [(evi, strip_nulls(encode_evidence_props(
                    ns=NS, id=evi, target_id=rid, evidence=ev) | {'created_at': to_iso(CREATED)}))])
        mutation_secs = time.perf_counter() - tm

        # selective invalidation: dirty queries from mutated keys
        dirty = set()
        for key in (mut.get('add') or []) + (mut.get('remove') or []) + [p['key'] for p in mut.get('proof_only') or []]:
            dirty |= key2q.get(key, set())
        ts = time.perf_counter()
        for qid in dirty:
            q = next(x for x in plans if x['query_id'] == qid)
            out, proofs = await eval_query_graph(store, q, idxs, texts)
            cache[qid] = {'answers': out, 'proofs': proofs}
        selective_secs = time.perf_counter() - ts

        # rerun-all reference
        reran, rerun_secs = await full_rerun()

        # compare
        mismatches = []
        for q in plans:
            qid = q['query_id']
            if cache[qid]['answers'] != reran[qid]['answers']:
                mismatches.append({'query_id': qid, 'kind': 'answers',
                                   'maintained': cache[qid]['answers'][:10], 'rerun': reran[qid]['answers'][:10]})
            elif cache[qid]['proofs'] != reran[qid]['proofs']:
                mismatches.append({'query_id': qid, 'kind': 'proofs'})
        report['stages'].append({
            'seq': seq, 'dirty_queries': sorted(dirty), 'n_queries': len(plans),
            'mutation_seconds': round(mutation_secs, 3),
            'selective_repair_seconds': round(selective_secs, 3),
            'rerun_all_seconds': round(rerun_secs, 3),
            'queries_repaired': len(dirty), 'queries_rerun': len(plans),
            'maintained_equals_rerun': not mismatches, 'mismatches': mismatches[:5],
        })
        print(f"seq {seq}: dirty {len(dirty)}/{len(plans)} selective {selective_secs:.2f}s vs rerun {rerun_secs:.2f}s equal={not mismatches}", flush=True)

    report['elapsed'] = round(time.perf_counter() - t0, 1)
    json.dump(report, open(REPORT, 'w'), indent=1)
    print('DONE saved-answer-repair', flush=True)


asyncio.run(main())
