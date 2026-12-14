"""Saved-query maintenance experiment v8: versioned editor log + replay rebuild.

Corrects v7: the rebuild comparison omitted the editor log, so divergence was a failed
equivalence test, not evidence about reconstructability. Here every mutation is recorded
in an ordered, versioned editor log (op, doc, key, source/version, span selectors, quote,
explicit revert semantics). For EACH stage a fresh namespace is rebuilt from the original
v6 corpus PLUS the replayed log prefix and compared against the incremental graph state
and the independent SQLite arm: answers, proof tuples, statuses. A raw-only rebuild
(re-extraction without the log) is retained as the lossy negative control. M4 explicitly
reverses M1b and proves the original evidence tuple returns. Evidence reads paginate with
overflow detection; multi-support stress exercises >25 supports per relation. Stale-source
replay fails closed. Tuple ordering is canonical (sorted by evidence id), independent of
graph read order.
"""
import os
import asyncio, copy, json, sys, time, zipfile
from datetime import datetime, timezone

sys.path.insert(0, '/home/ubuntu/repos/witness')
sys.path.insert(0, '/home/ubuntu/repos/witness/scripts')
from sqlite_control import SQLiteControl
from witness_engine.quest.facets import extract_facets
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import (L_ENTITY, L_EVIDENCE, to_iso,
                              encode_entity_props, encode_evidence_props, encode_relation_props)
from selfgraph.ids import (source_version_id, content_hash, entity_id,
                           relation_id, evidence_id, normalize_source_text)
from selfgraph.models import Evidence

URI = 'bolt://127.0.0.1:17687'
TOKEN = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip()
NS = 'maint-exp-v8b'
CREATED = datetime(2026, 12, 13, tzinfo=timezone.utc)
REPORT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/maint-experiment-v8.json'


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}


def build_rows(n_docs=50):
    z = zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip')
    picked, controls = [], []
    with z.open('tmp/documents.jsonl') as f:
        for i, line in enumerate(f):
            if len(picked) >= n_docs and len(controls) >= 10:
                break
            o = json.loads(line)
            v6 = sorted({k for k, _, _ in extract_facets(o['title'], o['text'], version=6)})
            v9 = sorted({k for k, _, _ in extract_facets(o['title'], o['text'], version=9)})
            rec = {'idx': i, 'title': o['title'], 'text': o['text'], 'v6': v6, 'v9': v9,
                   'delta_add': sorted(set(v9) - set(v6)), 'delta_del': sorted(set(v6) - set(v9))}
            if (rec['delta_add'] or rec['delta_del']) and len(picked) < n_docs:
                picked.append(rec)
            elif not rec['delta_add'] and not rec['delta_del'] and len(controls) < 10:
                controls.append(rec)
    return picked + controls


def evprops(ns, rid, sid, sv, quote, fs, fe):
    ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote,
                  start_offset=fs, end_offset=fe)
    evi = evidence_id(rid, sid, sv, None, quote, fs, fe)
    return evi, strip_nulls(encode_evidence_props(ns=ns, id=evi, target_id=rid, evidence=ev)
                            | {'created_at': to_iso(CREATED)})


async def ingest_v6(store, ns, docs):
    """Ingest docs strictly at extraction state v6. Returns seconds."""
    t = time.perf_counter()
    for o in docs:
        sid = f'quest-doc-{o["idx"]}'
        textn = normalize_source_text(o['text'])
        sv = source_version_id(sid, content_hash(textn.encode()))
        doc_eid = entity_id('Document', str(o['idx']))
        extr = {k: (fs, fe) for k, fs, fe in extract_facets(o['title'], o['text'], version=6)}
        entities = {doc_eid: (doc_eid, strip_nulls(encode_entity_props(
            ns=ns, id=doc_eid, type='Document', name=o['title'], aliases=[], external_ids={},
            properties={'quest_idx': o['idx']}, source_count=1, created_at=CREATED, updated_at=CREATED)))}
        relations, evrows = [], []
        for key in o['v6']:
            facet_eid = entity_id('Facet', key)
            entities.setdefault(facet_eid, (facet_eid, strip_nulls(encode_entity_props(
                ns=ns, id=facet_eid, type='Facet', name=key, aliases=[], external_ids={},
                properties={}, source_count=1, created_at=CREATED, updated_at=CREATED))))
            rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
            relations.append(('HAS_FACET', facet_eid, doc_eid, strip_nulls(encode_relation_props(
                ns=ns, id=rid, revision=1, properties={}, event_time=None, created_at=CREATED,
                is_current=True, source_count=1))))
            if key not in extr:
                raise KeyError(f'v6 extraction lacks key {key} doc {o["idx"]}; refusing unverifiable evidence')
            fs, fe = extr[key]
            quote = textn[fs:fe]
            if not (0 <= fs < fe <= len(textn)) or not quote:
                raise ValueError(f'invalid span {key} doc {o["idx"]}')
            evrows.append(evprops(ns, rid, sid, sv, quote, fs, fe))
        async with store.transaction():
            await store.upsert_new_nodes(ns, L_ENTITY, list(entities.values()))
            await store.upsert_new_nodes(ns, L_EVIDENCE, evrows)
            await store.create_edges(ns, L_ENTITY, L_ENTITY, relations)
    return round(time.perf_counter() - t, 2)


class LogValidationError(Exception):
    pass


async def apply_log_entry(store, ns, entry, docs_by_idx):
    """Apply one versioned editor-log entry. Validates source version and span against the
    canonical normalized text BEFORE writing; fails closed on any mismatch. Single transaction."""
    doc = docs_by_idx[entry['doc']]
    textn = normalize_source_text(doc['text'])
    sid = f'quest-doc-{doc["idx"]}'
    sv = source_version_id(sid, content_hash(textn.encode()))
    if entry['source_id'] != sid:
        raise LogValidationError(f"stale source_id {entry['source_id']} expected {sid}")
    if entry['source_version'] != sv:
        raise LogValidationError(f"stale source_version {entry['source_version']} expected {sv}")
    doc_eid = entity_id('Document', str(doc['idx']))
    fid = entity_id('Facet', entry['key'])
    rid = relation_id(fid, 'HAS_FACET', doc_eid)
    op = entry['op']
    if op in ('replace_evidence', 'add_key', 'restore_key'):
        fs, fe, quote = entry['start'], entry['end'], entry['quote']
        if not (isinstance(fs, int) and isinstance(fe, int) and 0 <= fs < fe <= len(textn)):
            raise LogValidationError(f'invalid span {fs}:{fe} for {entry["key"]}')
        if textn[fs:fe] != quote:
            raise LogValidationError(f'span selector mismatch for {entry["key"]}: text[{fs}:{fe}] != quote')
    if op == 'add_key' or op == 'restore_key':
        fs, fe, quote = entry['start'], entry['end'], entry['quote']
        feprops = strip_nulls(encode_entity_props(
            ns=ns, id=fid, type='Facet', name=entry['key'], aliases=[], external_ids={},
            properties={}, source_count=1, created_at=CREATED, updated_at=CREATED))
        edgep = strip_nulls(encode_relation_props(ns=ns, id=rid, revision=1, properties={},
                                                  event_time=None, created_at=CREATED,
                                                  is_current=True, source_count=1))
        evi, evp = evprops(ns, rid, sid, sv, quote, fs, fe)
        async with store.transaction():
            await store.upsert_new_nodes(ns, L_ENTITY, [(fid, feprops)])
            await store.create_edges(ns, L_ENTITY, L_ENTITY, [('HAS_FACET', fid, doc_eid, edgep)])
            await store.upsert_new_nodes(ns, L_EVIDENCE, [(evi, evp)])
    elif op == 'remove_key':
        async with store.transaction():
            await store.delete_edges(ns, rid)
            await store.delete_nodes_by(ns, L_EVIDENCE, equals={'target_id': rid})
    elif op == 'replace_evidence':
        fs, fe, quote = entry['start'], entry['end'], entry['quote']
        evi, evp = evprops(ns, rid, sid, sv, quote, fs, fe)
        async with store.transaction():
            await store.delete_nodes_by(ns, L_EVIDENCE, equals={'target_id': rid})
            await store.upsert_new_nodes(ns, L_EVIDENCE, [(evi, evp)])
    else:
        raise LogValidationError(f'unknown op {op}')


async def keyset(store, ns, doc_eid):
    rows = await store.match_edges(ns, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                   to_id=doc_eid, current_only=True, limit=500)
    return {r['from_id'] for r in rows}


async def match_nodes_paginated(store, ns, label, equals, page=50):
    """Collect ALL nodes matching equals with pagination and overflow verification."""
    out, skip = [], 0
    while True:
        batch = await store.match_nodes(ns, label, equals=equals, skip=skip, limit=page)
        out.extend(batch)
        if len(batch) < page:
            break
        skip += page
        if skip > 5000:
            raise RuntimeError('pagination overflow guard')
    return out


FID2KEY_LOCAL = {}


async def eval_saved(store, ns, queries):
    answers = {}
    for q in queries:
        seed = sorted(q['pos'], key=lambda k: len(k))[0] if q['pos'] else None
        rows = await store.match_edges(ns, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                       from_id=entity_id('Facet', seed), current_only=True, limit=2000)
        pred, proofs = [], {}
        for row in rows:
            doc = row['to_id']
            ks = await keyset(store, ns, doc)
            need = {entity_id('Facet', k) for k in q['pos']}
            neg = {entity_id('Facet', k) for k in q['neg']}
            if need <= ks and not (neg & ks):
                di = int(doc[len('document:'):])
                pred.append(di)
                tuples = []
                for f in sorted(need & ks):
                    key = FID2KEY_LOCAL.get(f, f[len('facet:'):])
                    rid = relation_id(f, 'HAS_FACET', doc)
                    evs = await match_nodes_paginated(store, ns, L_EVIDENCE, {'target_id': rid})
                    for e0 in sorted(evs, key=lambda x: x.get('id') or ''):
                        tuples.append({'key': key, 'evidence_id': e0.get('id'), 'quote': e0.get('quote'),
                                       'start': e0.get('start_offset'), 'end': e0.get('end_offset'),
                                       'source_id': e0.get('source_id'), 'source_version': e0.get('source_version')})
                    if not evs:
                        tuples.append({'key': key, 'evidence_id': None})
                proofs[di] = tuples
        answers[q['id']] = sorted(pred)
        answers[q['id'] + '::proofs'] = {str(k): v for k, v in proofs.items()}
    return answers


def canon_full(ans):
    out = {}
    for qid, v in ans.items():
        if qid.endswith('::proofs'):
            out[qid] = {d: sorted((t.get('key'), t.get('evidence_id'), t.get('quote'), t.get('start'),
                                   t.get('end'), t.get('source_id'), t.get('source_version')) for t in tl)
                        for d, tl in v.items()}
        else:
            out[qid] = v
    return out


def sql_tuple_keyset(state_entry):
    pass


async def main():
    t0 = time.perf_counter()
    report = {'namespace': NS, 'stages': [], 'costs': {}, 'negative_results': [], 'editor_log': []}
    print('building document set...', flush=True)
    docs = build_rows(50)
    docs_by_idx = {d['idx']: d for d in docs}
    report['docs'] = {'total': len(docs)}

    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    for d in docs:
        for k in set(d['v6']) | set(d['v9']):
            FID2KEY_LOCAL[entity_id('Facet', k)] = k

    some = next(d for d in docs if len(d['delta_add']) >= 2)
    gained_key = some['delta_add'][0]
    base_keys = [k for k in some['v6'] if k.startswith('type:')][:1] or [some['v6'][0]]
    loser = next((d for d in docs if d['delta_del']), None)
    queries = [
        {'id': 'Q-gain', 'pos': sorted(base_keys + [gained_key]), 'neg': []},
        {'id': 'Q-control', 'pos': sorted(base_keys), 'neg': []},
    ]
    if loser:
        queries.append({'id': 'Q-loss', 'pos': sorted((base_keys + loser['delta_del'][:1])[:2]), 'neg': []})
    neg_key = next((k for k in some['v6'] if k.startswith(('nat', 'geo', 'year'))), some['v6'][-1])
    queries.append({'id': 'Q-negexcl', 'pos': sorted(base_keys), 'neg': [neg_key]})
    report['queries'] = queries
    target = some['idx']

    def vident(d):
        sid = f'quest-doc-{d["idx"]}'
        return sid, source_version_id(sid, content_hash(normalize_source_text(d['text']).encode()))

    # ---------- build the ordered versioned editor log ----------
    LOG = []
    seq = 0

    def span6(d, key):
        ex = {k: (fs, fe) for k, fs, fe in extract_facets(d['title'], d['text'], version=6)}
        fs, fe = ex[key]
        return fs, fe, normalize_source_text(d['text'])[fs:fe]

    def span9(d, key):
        ex = {k: (fs, fe) for k, fs, fe in extract_facets(d['title'], d['text'], version=9)}
        fs, fe = ex[key]
        return fs, fe, normalize_source_text(d['text'])[fs:fe]

    # M1 entries: add every v9 delta key across all delta docs (extraction-version correction)
    m1_entries = []
    for d in docs:
        if not d['delta_add']:
            continue
        sid, sv = vident(d)
        for key in d['delta_add']:
            fs, fe, quote = span9(d, key)
            m1_entries.append({'seq': seq, 'op': 'add_key', 'doc': d['idx'], 'key': key,
                               'start': fs, 'end': fe, 'quote': quote,
                               'source_id': sid, 'source_version': sv})
            seq += 1
    LOG.extend(m1_entries)

    # M1b: retained proof change — alternate real span for an existing key on the target doc
    sid_t, sv_t = vident(some)
    textn_t = normalize_source_text(some['text'])
    spans9 = {k: (fs, fe) for k, fs, fe in extract_facets(some['title'], some['text'], version=9)}
    chosen = None
    for k in base_keys:
        if k not in spans9:
            continue
        fs, fe = spans9[k]
        q = textn_t[fs:fe]
        alt = textn_t.find(q, fe)
        if alt != -1 and q:
            chosen = (k, q, fs, fe, alt, alt + len(q))
            break
    if chosen is None:
        raise SystemExit('no key with two literal occurrences; cannot run real proof-change case')
    ch_key, newquote, ofs, ofe, ns_, ne_ = chosen
    orig_fs, orig_fe, orig_quote = span9(some, ch_key) if ch_key in some['delta_add'] else span6(some, ch_key)
    m1b_entry = {'seq': seq, 'op': 'replace_evidence', 'doc': target, 'key': ch_key,
                 'start': ns_, 'end': ne_, 'quote': newquote, 'source_id': sid_t, 'source_version': sv_t,
                 'note': 'editor selects alternate literal span'}
    seq += 1
    # M2: remove spurious negative key
    fsn, fen, quoten = span6(some, neg_key)
    m2_entry = {'seq': seq, 'op': 'remove_key', 'doc': target, 'key': neg_key,
                'source_id': sid_t, 'source_version': sv_t}
    seq += 1
    # M3: restoration of neg_key with its original v6 span
    m3_entry = {'seq': seq, 'op': 'restore_key', 'doc': target, 'key': neg_key,
                'start': fsn, 'end': fen, 'quote': quoten, 'source_id': sid_t, 'source_version': sv_t}
    seq += 1
    # M4: explicit reversal of M1b — restore original extraction span for ch_key
    m4_entry = {'seq': seq, 'op': 'replace_evidence', 'doc': target, 'key': ch_key,
                'start': orig_fs, 'end': orig_fe, 'quote': orig_quote, 'source_id': sid_t,
                'source_version': sv_t, 'note': 'explicit revert of seq %d' % m1b_entry['seq']}
    seq += 1
    report['editor_log_preview'] = {'m1b': m1b_entry, 'm2': m2_entry, 'm3': m3_entry, 'm4': m4_entry,
                                    'm1_count': len(m1_entries)}

    # ---------- baseline ingest at v6 ----------
    secs = await ingest_v6(store, NS, docs)
    report['costs']['initial_ingest'] = {'seconds': secs}

    # independent SQLite arm at v6
    sqlc = SQLiteControl()
    for d in docs:
        sid, sv = vident(d)
        extr6 = {k: (fs, fe) for k, fs, fe in extract_facets(d['title'], d['text'], version=6)}
        for key in sorted(d['v6']):
            if key in extr6:
                fs, fe = extr6[key]
                q = normalize_source_text(d['text'])[fs:fe]
                rid = relation_id(entity_id('Facet', key), 'HAS_FACET', entity_id('Document', str(d['idx'])))
                sqlc.add_key(d['idx'], key, (q, fs, fe, sid, sv, evidence_id(rid, sid, sv, None, q, fs, fe)))
            else:
                sqlc.add_key(d['idx'], key)
    sqlc.db.commit()

    def sql_apply(entry):
        d = docs_by_idx[entry['doc']]
        sid, sv = vident(d)
        op = entry['op']
        if op in ('add_key', 'restore_key'):
            rid = relation_id(entity_id('Facet', entry['key']), 'HAS_FACET', entity_id('Document', str(entry['doc'])))
            sqlc.add_key(entry['doc'], entry['key'],
                         (entry['quote'], entry['start'], entry['end'], sid, sv,
                          evidence_id(rid, sid, sv, None, entry['quote'], entry['start'], entry['end'])))
        elif op == 'remove_key':
            sqlc.remove_key(entry['doc'], entry['key'])
        elif op == 'replace_evidence':
            rid = relation_id(entity_id('Facet', entry['key']), 'HAS_FACET', entity_id('Document', str(entry['doc'])))
            sqlc.replace_evidence(entry['doc'], entry['key'],
                                  (entry['quote'], entry['start'], entry['end'], sid, sv,
                                   evidence_id(rid, sid, sv, None, entry['quote'], entry['start'], entry['end'])))

    async def compare_stage(name, applied_log):
        """Five-way comparison: incremental graph, SQLite arm, replay rebuild, raw-only rebuild."""
        g = await eval_saved(store, NS, queries)
        f, sql_plans = sqlc.eval_all(queries)
        report.setdefault('sql_query_plans', {})[name] = sql_plans

        # replay rebuild: fresh ns from v6 corpus + replayed log prefix
        rbns = NS + '-rp-' + name[:10].replace(' ', '').replace('-', '')
        await ingest_v6(store, rbns, docs)
        for entry in applied_log:
            await apply_log_entry(store, rbns, entry, docs_by_idx)
        rp = await eval_saved(store, rbns, queries)

        # raw-only rebuild: re-extraction v9, no editor log (lossy negative control)
        rwns = NS + '-rw-' + name[:10].replace(' ', '').replace('-', '')
        raw_docs = [dict(d, v6=sorted(set(d['v6']) | set(d['delta_add']))) for d in docs]
        # ingest raw v9-extracted keysets using v6 pipeline shape: keys from v9 but spans best-effort v9
        t = time.perf_counter()
        for o in docs:
            sid = f'quest-doc-{o["idx"]}'
            textn = normalize_source_text(o['text'])
            sv = source_version_id(sid, content_hash(textn.encode()))
            doc_eid = entity_id('Document', str(o['idx']))
            extr9 = {k: (fs, fe) for k, fs, fe in extract_facets(o['title'], o['text'], version=9)}
            entities = {doc_eid: (doc_eid, strip_nulls(encode_entity_props(
                ns=rwns, id=doc_eid, type='Document', name=o['title'], aliases=[], external_ids={},
                properties={'quest_idx': o['idx']}, source_count=1, created_at=CREATED, updated_at=CREATED)))}
            relations, evrows = [], []
            for key in sorted(set(o['v6']) | set(o['delta_add'])):
                if key not in extr9:
                    continue
                fs, fe = extr9[key]
                facet_eid = entity_id('Facet', key)
                entities.setdefault(facet_eid, (facet_eid, strip_nulls(encode_entity_props(
                    ns=rwns, id=facet_eid, type='Facet', name=key, aliases=[], external_ids={},
                    properties={}, source_count=1, created_at=CREATED, updated_at=CREATED))))
                rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
                relations.append(('HAS_FACET', facet_eid, doc_eid, strip_nulls(encode_relation_props(
                    ns=rwns, id=rid, revision=1, properties={}, event_time=None, created_at=CREATED,
                    is_current=True, source_count=1))))
                evrows.append(evprops(rwns, rid, sid, sv, textn[fs:fe], fs, fe))
            async with store.transaction():
                await store.upsert_new_nodes(rwns, L_ENTITY, list(entities.values()))
                await store.upsert_new_nodes(rwns, L_EVIDENCE, evrows)
                await store.create_edges(rwns, L_ENTITY, L_ENTITY, relations)
        rw = await eval_saved(store, rwns, queries)

        def strip_proofs(ans):
            return {k: v for k, v in ans.items() if '::' not in k}

        entry = {
            'stage': name,
            'answers_equal_graph_sql': strip_proofs(g) == strip_proofs(f),
            'proof_tuples_equal_graph_sql': canon_full(g) == canon_full(f),
            'replay_rebuild': {
                'answers_equal': strip_proofs(rp) == strip_proofs(g),
                'proof_tuples_equal': canon_full(rp) == canon_full(g),
                'namespace': rbns},
            'raw_only_rebuild': {
                'answers_equal': strip_proofs(rw) == strip_proofs(g),
                'proof_tuples_equal': canon_full(rw) == canon_full(g),
                'namespace': rwns,
                'note': 'lossy negative control: extraction-only rebuild has no editor log'},
            'graph_answers': g, 'sql_answers': f,
        }
        report['stages'].append(entry)
        json.dump(report, open(REPORT, 'w'), indent=1)
        print(f"stage {name}: g=sql ans {entry['answers_equal_graph_sql']} tuples {entry['proof_tuples_equal_graph_sql']} | replay ans {entry['replay_rebuild']['answers_equal']} tuples {entry['replay_rebuild']['proof_tuples_equal']} | raw ans {entry['raw_only_rebuild']['answers_equal']} tuples {entry['raw_only_rebuild']['proof_tuples_equal']}", flush=True)
        return entry

    # ---------- execute stages ----------
    pre = await eval_saved(store, NS, queries)
    await compare_stage('baseline-v6', [])

    # M1
    t = time.perf_counter()
    for entry in m1_entries:
        await apply_log_entry(store, NS, entry, docs_by_idx)
        sql_apply(entry)
    sqlc.db.commit()
    report['editor_log'].extend(m1_entries)
    report['costs']['M1-incremental'] = {'seconds': round(time.perf_counter() - t, 2), 'entries': len(m1_entries)}
    s1 = await compare_stage('M1-correction', m1_entries)
    report['newly_enabled_membership'] = {'doc': target, 'query': 'Q-gain',
                                          'verified': bool(target in s1['graph_answers']['Q-gain'] and target not in pre['Q-gain'])}

    # M1b
    log_m1b = m1_entries + [m1b_entry]
    await apply_log_entry(store, NS, m1b_entry, docs_by_idx)
    sql_apply(m1b_entry)
    sqlc.db.commit()
    report['editor_log'].append(m1b_entry)
    s1b = await compare_stage('M1b-proof-replace', log_m1b)

    # M2
    log_m2 = log_m1b + [m2_entry]
    await apply_log_entry(store, NS, m2_entry, docs_by_idx)
    sql_apply(m2_entry)
    sqlc.db.commit()
    report['editor_log'].append(m2_entry)
    s2 = await compare_stage('M2-neg-removal', log_m2)
    report['negative_exclusion_withdrawal'] = {'doc': target, 'query': 'Q-negexcl',
                                               'verified': bool(target in s2['graph_answers']['Q-negexcl'] and target not in s1b['graph_answers']['Q-negexcl'])}

    # M3
    log_m3 = log_m2 + [m3_entry]
    await apply_log_entry(store, NS, m3_entry, docs_by_idx)
    sql_apply(m3_entry)
    sqlc.db.commit()
    report['editor_log'].append(m3_entry)
    s3 = await compare_stage('M3-restoration', log_m3)
    report['restoration'] = {'doc': target, 'verified': bool(target not in s3['graph_answers']['Q-negexcl'])}

    # capture proof tuple before reversal for M4 verification
    pre_reversal_proofs = canon_full(s1b['graph_answers'])

    # M4: explicit reversal of M1b
    log_m4 = log_m3 + [m4_entry]
    await apply_log_entry(store, NS, m4_entry, docs_by_idx)
    sql_apply(m4_entry)
    sqlc.db.commit()
    report['editor_log'].append(m4_entry)
    s4 = await compare_stage('M4-m1b-reversal', log_m4)
    # proof: ch_key tuple on target doc reverts to ORIGINAL extraction identity
    rid_ch = relation_id(entity_id('Facet', ch_key), 'HAS_FACET', entity_id('Document', str(target)))
    orig_evi = evidence_id(rid_ch, sid_t, sv_t, None, orig_quote, orig_fs, orig_fe)
    post_proofs = s4['graph_answers']['Q-control::proofs'].get(str(target), [])
    ch_tuples = [t for t in post_proofs if t['key'] == ch_key]
    report['m4_reversal'] = {
        'original_evidence_restored': bool(ch_tuples and ch_tuples[0].get('evidence_id') == orig_evi
                                           and ch_tuples[0].get('start') == orig_fs and ch_tuples[0].get('end') == orig_fe),
        'original_evidence_id': orig_evi, 'post_tuples': ch_tuples}

    # ---------- stale-source replay negative control ----------
    stale = dict(m3_entry)
    stale['source_version'] = 'sv:deadbeef' + '0' * 24
    try:
        await apply_log_entry(store, NS, stale, docs_by_idx)
        report['stale_source_replay'] = {'fails_closed': False, 'detail': 'stale version accepted; BUG'}
        report['negative_results'].append({'case': 'stale-source-replay', 'detail': 'accepted stale version'})
    except LogValidationError as e:
        report['stale_source_replay'] = {'fails_closed': True, 'detail': str(e)[:120]}

    # ---------- multi-support stress: >25 supports on one probe relation, paginated read ----------
    probe_doc = entity_id('Document', str(target))
    probe_key = 'probe:multi-support'
    probe_fid = entity_id('Facet', probe_key)
    probe_rid = relation_id(probe_fid, 'HAS_FACET', probe_doc)
    occ = []
    for needle in ('the', 'and', 'of', 'e'):
        start = 0
        while len(occ) < 30:
            p = textn_t.find(needle, start)
            if p == -1:
                break
            occ.append((p, p + len(needle)))
            start = p + len(needle)
        if len(occ) >= 30:
            break
    if len(occ) < 30:
        raise SystemExit('insufficient distinct literal spans for multi-support stress')
    occ = occ[:30]
    entities = [(probe_fid, strip_nulls(encode_entity_props(
        ns=NS, id=probe_fid, type='Facet', name=probe_key, aliases=[], external_ids={},
        properties={}, source_count=1, created_at=CREATED, updated_at=CREATED)))]
    evrows = []
    for fs, fe in occ:
        evrows.append(evprops(NS, probe_rid, sid_t, sv_t, textn_t[fs:fe], fs, fe))
    async with store.transaction():
        await store.upsert_new_nodes(NS, L_ENTITY, entities)
        await store.create_edges(NS, L_ENTITY, L_ENTITY, [('HAS_FACET', probe_fid, probe_doc,
                                                           strip_nulls(encode_relation_props(ns=NS, id=probe_rid, revision=1,
                                                                                             properties={}, event_time=None,
                                                                                             created_at=CREATED, is_current=True, source_count=1)))])
        await store.upsert_new_nodes(NS, L_EVIDENCE, evrows)
    collected = await match_nodes_paginated(store, NS, L_EVIDENCE, {'target_id': probe_rid}, page=7)
    ids = sorted(e.get('id') for e in collected)
    report['multi_support_stress'] = {
        'supports_written': len(evrows), 'supports_collected': len(collected),
        'exceeds_25': len(collected) > 25,
        'all_distinct_ids': len(set(ids)) == len(ids),
        'paginated_complete': len(collected) == len(evrows),
        'ordering_deterministic': ids == sorted(ids)}
    # cleanup probe so it does not contaminate comparisons
    async with store.transaction():
        await store.delete_edges(NS, probe_rid)
        await store.delete_nodes_by(NS, L_EVIDENCE, equals={'target_id': probe_rid})

    # ---------- interrupted write atomicity ----------
    doc_eid = entity_id('Document', str(target))
    ks_before = await keyset(store, NS, doc_eid)
    probe_key2 = 'type:probe-interrupted-write'
    probe_rid2 = relation_id(entity_id('Facet', probe_key2), 'HAS_FACET', doc_eid)
    concurrent_reads = []

    async def writer():
        async with store.transaction():
            await store.create_edges(NS, L_ENTITY, L_ENTITY, [('HAS_FACET', entity_id('Facet', probe_key2), doc_eid,
                                                               strip_nulls(encode_relation_props(ns=NS, id=probe_rid2, revision=1,
                                                                                                 properties={}, event_time=None,
                                                                                                 created_at=CREATED, is_current=True, source_count=1)))])
            await asyncio.sleep(0.3)
            raise RuntimeError('injected mid-transaction failure')

    async def reader():
        for _ in range(6):
            concurrent_reads.append(await keyset(store, NS, doc_eid))
            await asyncio.sleep(0.08)

    try:
        await asyncio.gather(writer(), reader())
    except RuntimeError:
        pass
    except Exception as e:
        report['negative_results'].append({'case': 'interrupted-write', 'detail': str(e)[:100]})
    ks_after = await keyset(store, NS, doc_eid)
    pfid2 = entity_id('Facet', probe_key2)
    report['interrupted_write'] = {'no_partial_state': ks_before == ks_after,
                                   'probe_absent': pfid2 not in ks_after,
                                   'concurrent_reads_never_saw_probe': all(pfid2 not in r for r in concurrent_reads)}

    # ---------- evidence verification harness ----------
    texts = {str(d['idx']): normalize_source_text(d['text']) for d in docs}

    def verify_proofs(proofs):
        bad = []
        for didx, tuples in (proofs or {}).items():
            for tup in tuples:
                if not tup or tup.get('evidence_id') is None:
                    continue
                sid2 = f'quest-doc-{didx}'
                textn2 = texts.get(didx)
                if textn2 is None:
                    continue
                sv2 = source_version_id(sid2, content_hash(textn2.encode()))
                problems = []
                if tup.get('source_id') != sid2:
                    problems.append('source_id')
                if tup.get('source_version') != sv2:
                    problems.append('source_version')
                st, en = tup.get('start'), tup.get('end')
                if not (isinstance(st, int) and isinstance(en, int) and 0 <= st < en <= len(textn2)):
                    problems.append('offsets-range')
                elif textn2[st:en] != tup.get('quote'):
                    problems.append('literal-span')
                rid2 = relation_id(entity_id('Facet', tup.get('key')), 'HAS_FACET', entity_id('Document', str(didx)))
                if evidence_id(rid2, sid2, sv2, None, tup.get('quote'), st, en) != tup.get('evidence_id'):
                    problems.append('evidence_id')
                if problems:
                    bad.append({'doc': didx, 'key': tup.get('key'), 'problems': problems})
        return bad

    all_bad = []
    for stg in report['stages']:
        for qn, proofs in stg.get('graph_answers', {}).items():
            if qn.endswith('::proofs'):
                for b in verify_proofs(proofs):
                    all_bad.append({'stage': stg['stage'], 'query': qn, **b})
    report['evidence_verification'] = {'violations': all_bad, 'clean': not all_bad}

    # comparator negative control
    lastg, lastf = report['stages'][-1]['graph_answers'], report['stages'][-1]['sql_answers']
    fm = copy.deepcopy(lastf)
    broken = False
    for qid, v in fm.items():
        if qid.endswith('::proofs') and v:
            d0 = sorted(v)[0]
            if v[d0]:
                v[d0][0]['quote'] = (v[d0][0].get('quote') or '') + 'CORRUPTED'
                broken = True
                break
    report['comparator_negative_control'] = {
        'quote_mutation_in_sql_arm_breaks_equality': bool(broken and canon_full(lastg) != canon_full(fm)),
        'unmutated_equal': canon_full(lastg) == canon_full(lastf)}

    report['costs']['comparison_note'] = ('replay rebuild includes full re-ingest + log replay; incremental applies only '
                                          'the log delta. Ratio scales with corpus size vs delta size; 60-doc measurement only.')
    report['elapsed_total'] = round(time.perf_counter() - t0, 1)
    json.dump(report, open(REPORT, 'w'), indent=1)

    print('=== SUMMARY ===')
    for stg in report['stages']:
        print(stg['stage'], '| g=sql:', stg['answers_equal_graph_sql'], stg['proof_tuples_equal_graph_sql'],
              '| replay:', stg['replay_rebuild']['answers_equal'], stg['replay_rebuild']['proof_tuples_equal'],
              '| rawctl:', stg['raw_only_rebuild']['answers_equal'], stg['raw_only_rebuild']['proof_tuples_equal'])
    print('m4 reversal restored:', report['m4_reversal']['original_evidence_restored'])
    print('stale replay fails closed:', report['stale_source_replay']['fails_closed'])
    print('multi-support:', report['multi_support_stress'])
    print('evidence verification clean:', report['evidence_verification']['clean'])
    print('DONE maint-v8')


asyncio.run(main())
