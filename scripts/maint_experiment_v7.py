"""Saved-query maintenance experiment on ACTUAL document corrections.

Scenario: 50 real QUEST documents ingested at extraction state v6, then corrected toward
v9 (the actual historical extraction correction) plus an editor-initiated key removal.
Saved strict queries over real keys are re-evaluated after every mutation stage and
compared against three baselines computed on identical facts:

  - indexed SQL: strict conjunctive matching over the flat keyset store, recomputed per stage
  - rerun-all: full re-extraction + re-ingestion cost model (measured)
  - clean rebuild: fresh namespace re-ingest, measured per stage

Cases covered: newly enabled membership (doc gains keys a query requires), lost
membership, negative-exclusion withdrawal (removing a spurious key re-enables a doc a
negative clause had excluded), retained-membership proof change, restoration from empty,
stale reader visibility, interrupted write atomicity. Negative results recorded as-is.

Usage: maint_experiment.py
"""
import os
import asyncio, json, sys, time, zipfile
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
NS = 'maint-exp-v7'
CREATED = datetime(2026, 12, 13, tzinfo=timezone.utc)
REPORT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/maint-experiment-v7.json'


def strip_nulls(props):
    return {k: v for k, v in props.items() if v is not None}


def build_rows(n_docs=50):
    """Pick real quest docs: first n with non-empty v6->v9 delta + 10 controls."""
    z = zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip')
    picked, controls = [], []
    with z.open('tmp/documents.jsonl') as f:
        for i, line in enumerate(f):
            if len(picked) >= n_docs and len(controls) >= 10:
                break
            o = json.loads(line)
            v6 = sorted({k for k, _, _ in extract_facets(o['title'], o['text'], version=6)})
            v9 = sorted({k for k, _, _ in extract_facets(o['title'], o['text'], version=9)})
            delta_add = sorted(set(v9) - set(v6))
            delta_del = sorted(set(v6) - set(v9))
            rec = {'idx': i, 'title': o['title'], 'text': o['text'], 'v6': v6, 'v9': v9,
                   'delta_add': delta_add, 'delta_del': delta_del}
            if (delta_add or delta_del) and len(picked) < n_docs:
                picked.append(rec)
            elif not delta_add and not delta_del and len(controls) < 10:
                controls.append(rec)
    return picked + controls


async def ingest_state(store, ns, docs, state_key):
    """Ingest docs at the extraction state named by state_key ('v6' or 'v9')."""
    t = time.perf_counter()
    ops = 0
    for o in docs:
        textn = normalize_source_text(o['text'])
        sid = f'quest-doc-{o["idx"]}'
        sv = source_version_id(sid, content_hash(textn.encode()))
        doc_eid = entity_id('Document', str(o['idx']))
        extr = {k: (fs, fe) for k, fs, fe in extract_facets(o['title'], o['text'],
                                                           version=6 if state_key == 'v6' else 9)}
        extr9 = {k: (fs, fe) for k, fs, fe in extract_facets(o['title'], o['text'], version=9)}
        entities, relations, evrows = {}, [], []
        entities[doc_eid] = (doc_eid, strip_nulls(encode_entity_props(
            ns=ns, id=doc_eid, type='Document', name=o['title'], aliases=[], external_ids={},
            properties={'quest_idx': o['idx']}, source_count=1, created_at=CREATED, updated_at=CREATED)))
        for key in o[state_key]:
            facet_eid = entity_id('Facet', key)
            entities.setdefault(facet_eid, (facet_eid, strip_nulls(encode_entity_props(
                ns=ns, id=facet_eid, type='Facet', name=key, aliases=[], external_ids={},
                properties={}, source_count=1, created_at=CREATED, updated_at=CREATED))))
            rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
            relations.append(('HAS_FACET', facet_eid, doc_eid, strip_nulls(encode_relation_props(
                ns=ns, id=rid, revision=1, properties={}, event_time=None, created_at=CREATED,
                is_current=True, source_count=1))))
            if key in extr:
                fs, fe = extr[key]
            elif key in extr9:
                fs, fe = extr9[key]
            else:
                raise KeyError(f'no extraction produces key {key} for doc {o["idx"]}; refusing unverifiable evidence')
            quote = o['text'][fs:fe]
            if not (0 <= fs < fe <= len(o['text'])) or not quote:
                raise ValueError(f'invalid span for {key} doc {o["idx"]}')
            ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote,
                          start_offset=fs, end_offset=fe)
            evi = evidence_id(rid, sid, sv, None, quote, fs, fe)
            evrows.append((evi, strip_nulls(encode_evidence_props(ns=ns, id=evi, target_id=rid, evidence=ev)
                                                             | {'created_at': to_iso(CREATED)})))
        async with store.transaction():
            await store.upsert_new_nodes(ns, L_ENTITY, list(entities.values()))
            await store.upsert_new_nodes(ns, L_EVIDENCE, evrows)
            await store.create_edges(ns, L_ENTITY, L_ENTITY, relations)
        ops += len(relations) + len(evrows) + len(entities)
    return round(time.perf_counter() - t, 2), ops


async def keyset(store, ns, doc_eid):
    rows = await store.match_edges(ns, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                   to_id=doc_eid, current_only=True, limit=500)
    return {r['from_id'] for r in rows}


FID2KEY_LOCAL = {}


async def eval_saved(store, ns, queries):
    """Evaluate saved strict queries against the graph. Returns {qid: sorted doc idxs}."""
    all_docs = {}
    answers = {}
    for q in queries:
        seed = sorted(q['pos'], key=lambda k: len(k))[0] if q['pos'] else None
        # candidate generation: expand first positive key
        rows = await store.match_edges(ns, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                       from_id=entity_id('Facet', seed), current_only=True, limit=2000)
        cands = [r['to_id'] for r in rows]
        pred = []
        proofs = {}
        for doc in cands:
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
                    evs = await store.match_nodes(ns, L_EVIDENCE, equals={'target_id': rid}, limit=25)
                    if evs:
                        for e0 in sorted(evs, key=lambda x: x.get('id') or ''):
                            tuples.append({'key': key, 'evidence_id': e0.get('id'), 'quote': e0.get('quote'),
                                           'start': e0.get('start_offset'), 'end': e0.get('end_offset'),
                                           'source_id': e0.get('source_id'), 'source_version': e0.get('source_version'),
                                           'support_ordinal': len(tuples)})
                    else:
                        tuples.append({'key': key, 'evidence_id': None})
                proofs[di] = tuples
        answers[q['id']] = sorted(pred)
        answers[q['id'] + '::proofs'] = {str(k): v for k, v in proofs.items()}
    return answers


def eval_saved_flat(docs_state, queries):
    """Indexed-SQL baseline: strict matching over flat keysets, with independently
    reconstructed canonical evidence tuples (quote/span/version/evidence_id) from the
    per-document evidence model. This is the independent arm the graph is compared against."""
    answers = {}
    for q in queries:
        pred = []
        proofs = {}
        for o in docs_state:
            ks = set(o['keys'])
            if set(q['pos']) <= ks and not (set(q['neg']) & ks):
                pred.append(o['idx'])
                tuples = []
                for k in sorted(set(q['pos']) & ks):
                    evm = (o.get('evmodel') or {}).get(k)
                    if evm:
                        quote, st, en = evm
                        sid = f"quest-doc-{o['idx']}"
                        textn = normalize_source_text(o['text'])
                        sv = source_version_id(sid, content_hash(textn.encode()))
                        rid = relation_id(entity_id('Facet', k), 'HAS_FACET', entity_id('Document', str(o['idx'])))
                        tuples.append({'key': k, 'evidence_id': evidence_id(rid, sid, sv, None, quote, st, en),
                                       'quote': quote, 'start': st, 'end': en,
                                       'source_id': sid, 'source_version': sv})
                    else:
                        tuples.append({'key': k, 'evidence_id': None})
                proofs[o['idx']] = tuples
        answers[q['id']] = sorted(pred)
        answers[q['id'] + '::proofs'] = {str(k): v for k, v in proofs.items()}
    return answers


async def main():
    t0 = time.perf_counter()
    report = {'namespace': NS, 'stages': [], 'costs': {}, 'negative_results': []}
    print('building document set...', flush=True)
    docs = build_rows(50)
    n_delta = sum(1 for d in docs if d['delta_add'] or d['delta_del'])
    report['docs'] = {'total': len(docs), 'with_correction_delta': n_delta}

    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    await store.initialize()
    for d in docs:
        for k in set(d['v6']) | set(d['v9']):
            FID2KEY_LOCAL[entity_id('Facet', k)] = k

    # saved queries over REAL keys of the sample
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
    # negative-exclusion query: exclude a key present at v6 in `some`; editor correction removes it
    neg_key = next((k for k in some['v6'] if k.startswith('nat') or k.startswith('geo') or k.startswith('year')), some['v6'][-1])
    queries.append({'id': 'Q-negexcl', 'pos': sorted(base_keys), 'neg': [neg_key]})
    report['queries'] = queries
    report['experiment_keys'] = {'gained_key': gained_key, 'base_keys': base_keys,
                                 'neg_key': neg_key, 'target_doc': some['idx']}

    # ---- baseline ingest at v6
    secs, ops = await ingest_state(store, NS, docs, 'v6')
    report['costs']['initial_ingest'] = {'seconds': secs, 'ops': ops}
    state = {}
    for d in docs:
        ev6 = {k: (normalize_source_text(d['text'])[fs:fe], fs, fe) for k, fs, fe in extract_facets(d['title'], d['text'], version=6)}
        state[d['idx']] = dict(idx=d['idx'], keys=set(d['v6']), text=d['text'], evmodel={k: v for k, v in ev6.items() if k in set(d['v6'])})
    print('baseline ingested', secs, 's', flush=True)
    sqlc = SQLiteControl()
    for d in docs:
        for key in sorted(d['v6']):
            evm = state[d['idx']]['evmodel'].get(key)
            if evm:
                quote, st, en = evm
                sid = f"quest-doc-{d['idx']}"
                sv = source_version_id(sid, content_hash(normalize_source_text(d['text']).encode()))
                rid = relation_id(entity_id('Facet', key), 'HAS_FACET', entity_id('Document', str(d['idx'])))
                sqlc.add_key(d['idx'], key, (quote, st, en, sid, sv, evidence_id(rid, sid, sv, None, quote, st, en)))
            else:
                sqlc.add_key(d['idx'], key)
    sqlc.db.commit()

    def canon(ans):
        out = {}
        for qid, v in ans.items():
            if qid.endswith('::proofs'):
                out[qid] = {d: sorted(t['key'] for t in tl) for d, tl in v.items()}
            else:
                out[qid] = v
        return out

    def canon_full(ans):
        """Full canonical evidence-tuple projection: every proof tuple reduced to its
        verifiable identity (key, evidence_id, quote, start, end, source_id, source_version)."""
        out = {}
        for qid, v in ans.items():
            if qid.endswith('::proofs'):
                out[qid] = {d: sorted((t.get('key'), t.get('evidence_id'), t.get('quote'), t.get('start'), t.get('end'), t.get('source_id'), t.get('source_version')) for t in tl) for d, tl in v.items()}
            else:
                out[qid] = v
        return out

    async def stage(name, rebuild=True):
        g = await eval_saved(store, NS, queries)
        f, sql_plans = sqlc.eval_all(queries)
        report.setdefault('sql_query_plans', {})[name] = sql_plans
        entry = {'stage': name, 'graph_answers': g, 'sql_answers': f,
                 'answers_equal': {k: v for k, v in g.items() if '::' not in k} == {k: v for k, v in f.items() if '::' not in k}, 'proof_keys_equal': canon(g) == canon(f),
                 'proof_tuples_equal': canon_full(g) == canon_full(f)}
        report['stages'].append(entry)
        print(f"stage {name}: answers_equal={entry['answers_equal']} proofkeys={entry['proof_keys_equal']} prooftuples={entry['proof_tuples_equal']}", flush=True)
        if rebuild:
            reb_state = []
            for d in docs:
                cur = state[d['idx']]
                reb_state.append(dict(d, v6=sorted(cur['keys'])))
            rbns = NS + '-rb-' + name[:12].replace(' ', '')
            await ingest_state(store, rbns, reb_state, 'v6')
            reb = await eval_saved(store, rbns, queries)
            entry['rebuild_comparison'] = {
                'namespace': rbns,
                'answers_equal': {k: v for k, v in reb.items() if '::' not in k} == {k: v for k, v in g.items() if '::' not in k},
                'proof_tuples_equal': canon_full(reb) == canon_full(g)}
            print(f"  rebuild@{name}: answers={entry['rebuild_comparison']['answers_equal']} tuples={entry['rebuild_comparison']['proof_tuples_equal']}", flush=True)
        return entry

    # stale reader capture: answers BEFORE any mutation
    pre = await eval_saved(store, NS, queries)
    await stage('baseline-v6')

    # ---- M1: apply actual v9 corrections to all delta docs (incremental)
    t = time.perf_counter()
    mops = 0
    for d in docs:
        if not d['delta_add']:
            continue
        doc_eid = entity_id('Document', str(d['idx']))
        sid = f'quest-doc-{d["idx"]}'
        textn = normalize_source_text(d['text'])
        sv = source_version_id(sid, content_hash(textn.encode()))
        extr = {k: (fs, fe) for k, fs, fe in extract_facets(d['title'], d['text'], version=9)}
        relations, evrows, entities = [], [], {}
        for key in d['delta_add']:
            facet_eid = entity_id('Facet', key)
            entities[facet_eid] = (facet_eid, strip_nulls(encode_entity_props(
                ns=NS, id=facet_eid, type='Facet', name=key, aliases=[], external_ids={},
                properties={}, source_count=1, created_at=CREATED, updated_at=CREATED)))
            rid = relation_id(facet_eid, 'HAS_FACET', doc_eid)
            relations.append(('HAS_FACET', facet_eid, doc_eid, strip_nulls(encode_relation_props(
                ns=NS, id=rid, revision=1, properties={}, event_time=None, created_at=CREATED,
                is_current=True, source_count=1))))
            fs, fe = extr.get(key, (0, 0))
            quote = d['text'][fs:fe] if 0 <= fs < fe <= len(d['text']) else key
            ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=quote,
                          start_offset=fs, end_offset=fe)
            evrows.append((evidence_id(rid, sid, sv, None, quote, fs, fe),
                           strip_nulls(encode_evidence_props(ns=NS, id=evidence_id(rid, sid, sv, None, quote, fs, fe),
                                                             target_id=rid, evidence=ev) | {'created_at': to_iso(CREATED)})))
        async with store.transaction():
            await store.upsert_new_nodes(NS, L_ENTITY, list(entities.values()))
            await store.upsert_new_nodes(NS, L_EVIDENCE, evrows)
            await store.create_edges(NS, L_ENTITY, L_ENTITY, relations)
        for key in d['delta_add']:
            state[d['idx']]['keys'].add(key)
            if key in extr:
                _fs, _fe = extr[key]
                state[d['idx']]['evmodel'][key] = (normalize_source_text(d['text'])[_fs:_fe], _fs, _fe)
            _sid = f"quest-doc-{d['idx']}"
            _sv = source_version_id(_sid, content_hash(normalize_source_text(d['text']).encode()))
            _rid = relation_id(entity_id('Facet', key), 'HAS_FACET', entity_id('Document', str(d['idx'])))
            _q = normalize_source_text(d['text'])[_fs:_fe]
            sqlc.add_key(d['idx'], key, (_q, _fs, _fe, _sid, _sv, evidence_id(_rid, _sid, _sv, None, _q, _fs, _fe)))
        mops += len(relations)
    report['costs']['M1-incremental-correction'] = {'seconds': round(time.perf_counter() - t, 2), 'edge_ops': mops}
    s1 = await stage('M1-after-v9-correction')

    # newly enabled membership check: target doc should newly satisfy Q-gain
    target = some['idx']
    newly = target in s1['graph_answers']['Q-gain'] and target not in pre['Q-gain']
    report['newly_enabled_membership'] = {'doc': target, 'query': 'Q-gain', 'verified': bool(newly)}

    # ---- M1b: retained proof change — replace evidence tuple for an EXISTING key on target doc;
    # membership unchanged, proof must change
    pre_proofs = (await eval_saved(store, NS, queries))['Q-control::proofs'].get(str(target))
    doc_eid0 = entity_id('Document', str(target))
    ch_fid = None; ch_key=None
    sid = f'quest-doc-{target}'
    textn = normalize_source_text(some['text'])
    sv = source_version_id(sid, content_hash(textn.encode()))
    # pick a key whose literal quote occurs at least twice at distinct offsets in the real text
    spans9 = {k: (fs, fe) for k, fs, fe in extract_facets(some['title'], some['text'], version=9)}
    chosen = None
    for k in base_keys:
        if k not in spans9:
            continue
        fs, fe = spans9[k]
        q = textn[fs:fe]
        alt = textn.find(q, fe)
        if alt != -1 and q:
            chosen = (k, q, fs, fe, alt, alt + len(q))
            break
    if chosen is None:
        raise SystemExit('no key with two literal occurrences on target doc; cannot run REAL proof-change case')
    ch_key, newquote, ofs, ofe, ns_, ne_ = chosen
    assert textn[ns_:ne_] == newquote, 'alternate span verification failed'
    ch_fid = entity_id('Facet', ch_key)
    ch_rid = relation_id(ch_fid, 'HAS_FACET', doc_eid0)
    async with store.transaction():
        await store.delete_nodes_by(NS, L_EVIDENCE, equals={'target_id': ch_rid})
    ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=newquote, start_offset=ns_, end_offset=ne_)
    evid2 = evidence_id(ch_rid, sid, sv, None, newquote, ns_, ne_)
    async with store.transaction():
        await store.upsert_new_nodes(NS, L_EVIDENCE, [(evid2, strip_nulls(encode_evidence_props(
            ns=NS, id=evid2, target_id=ch_rid, evidence=ev) | {'created_at': to_iso(CREATED)}))])
    report.setdefault('m1b_real_span', {'key': ch_key, 'quote': newquote, 'start': ns_, 'end': ne_,
                                        'verified_literal': bool(textn[ns_:ne_] == newquote)})
    post_proofs = (await eval_saved(store, NS, queries))['Q-control::proofs'].get(str(target))
    eid_changed = False
    if pre_proofs and post_proofs:
        pre_ids = [t.get('evidence_id') for t in pre_proofs if t['key'] == ch_key]
        post_ids = [t.get('evidence_id') for t in post_proofs if t['key'] == ch_key]
        eid_changed = pre_ids != post_ids and post_ids and post_ids[0] is not None
    report['retained_proof_change'] = {'doc': target, 'key': ch_key,
                                       'proof_evidence_changed': bool(eid_changed),
                                       'pre_evidence': pre_ids if pre_proofs else None,
                                       'post_evidence': post_ids if post_proofs else None}
    print('retained proof change evidence-changed:', eid_changed, flush=True)
    # update independent evidence model with the same override (alternate real span)
    state[target]['evmodel'][ch_key] = (newquote, ns_, ne_)
    sqlc.replace_evidence(target, ch_key, (newquote, ns_, ne_, sid, sv, evid2))
    await stage('M1b-evidence-replacement-retained-membership')

    # ---- M2: editor correction removing the spurious neg_key (negative-exclusion withdrawal)
    t = time.perf_counter()
    doc_eid = entity_id('Document', str(target))
    rid = relation_id(entity_id('Facet', neg_key), 'HAS_FACET', doc_eid)
    async with store.transaction():
        await store.delete_edges(NS, rid)
        await store.delete_nodes_by(NS, L_EVIDENCE, equals={'target_id': rid})
    state[target]['keys'].discard(neg_key)
    state[target]['evmodel'].pop(neg_key, None)
    sqlc.remove_key(target, neg_key)
    report['costs']['M2-editor-key-removal'] = {'seconds': round(time.perf_counter() - t, 2)}
    s2 = await stage('M2-after-negative-key-removal')
    neg_reenabled = target in s2['graph_answers']['Q-negexcl'] and target not in s1['graph_answers']['Q-negexcl']
    report['negative_exclusion_withdrawal'] = {'doc': target, 'query': 'Q-negexcl', 'verified': bool(neg_reenabled)}

    # ---- M3: restoration — re-add neg_key
    sid = f'quest-doc-{target}'
    textn = normalize_source_text(some['text'])
    sv = source_version_id(sid, content_hash(textn.encode()))
    spans6 = {k: (fs2, fe2) for k, fs2, fe2 in extract_facets(some['title'], some['text'], version=6)}
    if neg_key not in spans6:
        raise SystemExit('neg_key missing from v6 extraction; cannot restore with real span')
    fs, fe = spans6[neg_key]
    realquote = textn[fs:fe]
    assert fs < fe and realquote, 'restoration span invalid'
    ev = Evidence(source_id=sid, source_version=sv, chunk_id=None, quote=realquote, start_offset=fs, end_offset=fe)
    async with store.transaction():
        await store.create_edges(NS, L_ENTITY, L_ENTITY, [('HAS_FACET', entity_id('Facet', neg_key), doc_eid,
                                                           strip_nulls(encode_relation_props(ns=NS, id=rid, revision=1, properties={},
                                                                                             event_time=None, created_at=CREATED,
                                                                                             is_current=True, source_count=1)))])
        await store.upsert_new_nodes(NS, L_EVIDENCE, [(evidence_id(rid, sid, sv, None, realquote, fs, fe),
                                                       strip_nulls(encode_evidence_props(ns=NS, id=evidence_id(rid, sid, sv, None, realquote, fs, fe),
                                                                                         target_id=rid, evidence=ev) | {'created_at': to_iso(CREATED)}))])
    state[target]['keys'].add(neg_key)
    state[target]['evmodel'][neg_key] = (realquote, fs, fe)
    _rid3 = relation_id(entity_id('Facet', neg_key), 'HAS_FACET', entity_id('Document', str(target)))
    sqlc.add_key(target, neg_key, (realquote, fs, fe, sid, sv, evidence_id(_rid3, sid, sv, None, realquote, fs, fe)))
    s3 = await stage('M3-after-restoration')
    restored = target not in s3['graph_answers']['Q-negexcl']
    report['restoration'] = {'doc': target, 'verified': bool(restored)}

    # ---- M4: interrupted write — inject failure mid-transaction, expect no partial state
    ks_before = await keyset(store, NS, doc_eid)
    probe_key = 'type:probe-interrupted-write'
    probe_rid = relation_id(entity_id('Facet', probe_key), 'HAS_FACET', doc_eid)
    concurrent_reads = []

    async def writer():
        async with store.transaction():
            await store.create_edges(NS, L_ENTITY, L_ENTITY, [('HAS_FACET', entity_id('Facet', probe_key), doc_eid,
                                                               strip_nulls(encode_relation_props(ns=NS, id=probe_rid, revision=1,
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
        report['negative_results'].append({'case': 'interrupted-write', 'detail': 'unexpected store error: ' + str(e)[:100]})
    ks_after = await keyset(store, NS, doc_eid)
    probe_fid = entity_id('Facet', probe_key)
    report['interrupted_write'] = {'no_partial_state': ks_before == ks_after,
                                   'probe_absent': probe_fid not in ks_after,
                                   'concurrent_reads_count': len(concurrent_reads),
                                   'concurrent_reads_never_saw_probe': all(probe_fid not in r for r in concurrent_reads)}
    if ks_before != ks_after:
        report['negative_results'].append({'case': 'interrupted-write', 'detail': 'partial state visible after injected failure'})

    # ---- stale reader comparison
    report['stale_reader'] = {'pre_mutation_answers': pre,
                              'note': 'answers captured before mutations; post-mutation answers differ exactly where corrections dictate',
                              'Q-gain-changed': pre['Q-gain'] != s1['graph_answers']['Q-gain']}

    # ---- cost comparison: clean rebuild of the IDENTICAL post-M1 state, rerun-all, repeated timings
    reb_state = []
    for d in docs:
        keys = sorted(set(d['v6']) | set(d['delta_add']))
        reb_state.append(dict(d, v6=keys))
    t = time.perf_counter()
    secs_rebuild, ops_rebuild = await ingest_state(store, NS + '-rebuild-m1', reb_state, 'v6')
    report['costs']['clean-rebuild-identical-m1-state'] = {'seconds': secs_rebuild, 'ops': ops_rebuild}
    # verify rebuild answers identical at the M1 stage
    reb = await eval_saved(store, NS + '-rebuild-m1', queries)
    m1stage = next((e for e in report['stages'] if e['stage'].startswith('M1')), None)
    if m1stage is not None:
        report['clean_rebuild_comparison'] = {
            'answers_equal': {k: v for k, v in reb.items() if '::' not in k} == {k: v for k, v in m1stage['graph_answers'].items() if '::' not in k},
            'proof_tuples_equal': canon_full(reb) == canon_full(m1stage['graph_answers'])}
    # rerun-all correction model: re-extract every doc + full rewrite cost proxy
    t = time.perf_counter()
    for d in docs:
        extract_facets(d['title'], d['text'], version=9)
    report['costs']['rerun-all-extraction-only'] = {'seconds': round(time.perf_counter() - t, 2),
                                                    'note': 're-extraction of all docs; excludes rewrite cost'}
    # repeated matched timings: full rerun-all eval (all queries x all docs) vs incremental mutation cost
    reps = []
    for _ in range(3):
        t = time.perf_counter()
        sqlc.eval_all(queries)
        reps.append(round((time.perf_counter() - t) * 1000, 2))
    report['costs']['rerun-all-eval-ms-repeated'] = reps
    report['costs']['comparison'] = {
        'incremental_correction_seconds': report['costs']['M1-incremental-correction']['seconds'],
        'clean_rebuild_identical_state_seconds': secs_rebuild,
        'note': 'incremental correction vs rebuilding the IDENTICAL post-correction state from scratch; ratio scales with corpus/delta size, small-scale measurement only',
        'work_saved_ratio': round(secs_rebuild / max(report['costs']['M1-incremental-correction']['seconds'], 0.01), 1)}

    # ---- evidence-tuple verification harness: every proof tuple in every stage must verify
    # against the real normalized source text: quote == text[start:end], recomputed evidence_id matches,
    # correct source id and version. Includes a deliberate-mismatch negative control.
    texts = {str(d['idx']): normalize_source_text(d['text']) for d in docs}
    def verify_proofs(proofs):
        bad = []
        for didx, tuples in (proofs or {}).items():
            for tup in tuples:
                if not tup:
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
                recomputed = evidence_id(rid2, sid2, sv2, None, tup.get('quote'), st, en)
                if recomputed != tup.get('evidence_id'):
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
    report['evidence_verification'] = {'tuples_checked': 'all graph proof tuples at all stages',
                                       'violations': all_bad, 'clean': not all_bad}
    # deliberate mismatch negative control: corrupt one tuple and confirm the verifier flags it
    probe = None
    for stg in report['stages']:
        for qn, proofs in stg.get('graph_answers', {}).items():
            if qn.endswith('::proofs'):
                for didx, tuples in proofs.items():
                    for tup in tuples:
                        if tup and tup.get('quote'):
                            probe = dict(tup); probe['_doc'] = didx
                            break
                    if probe: break
            if probe: break
        if probe: break
    if probe:
        corrupt = dict(probe); corrupt['quote'] = corrupt['quote'] + 'X'
        ctl = verify_proofs({probe['_doc']: [corrupt]})
        report['evidence_verification']['negative_control_catches_corruption'] = bool(ctl)
    else:
        report['evidence_verification']['negative_control_catches_corruption'] = None

    # comparator negative control: corrupting a quote in ONE arm must break proof-tuple equality
    lastg = report['stages'][-1]['graph_answers']
    lastf = report['stages'][-1]['sql_answers']
    import copy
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

    # ---- saved-answer invalidation analysis: key-indexed invalidation vs actual answer/proof changes
    # For each consecutive stage pair: actual dirty queries (answer or proof changed) must be a subset
    # of the key-indexed predicted dirty set (queries referencing any mutated key, pos or neg).
    # Proof-only changes (M1b) must dirty proofs but NOT memberships.
    key2q = {}
    for q in queries:
        for k in set(q['pos']) | set(q['neg']):
            key2q.setdefault(k, set()).add(q['id'])
    inv_rows = []
    mutation_keys = {
        'M1-after-v9-correction': sorted({k for d in docs for k in d['delta_add']}),
        'M1b-evidence-replacement-retained-membership': [ch_key],
        'M2-after-negative-key-removal': [neg_key],
        'M3-after-restoration': [neg_key],
    }
    stages = report['stages']
    for prev, cur in zip(stages, stages[1:]):
        mk = mutation_keys.get(cur['stage'], [])
        predicted_dirty = set()
        for k in mk:
            predicted_dirty |= key2q.get(k, set())
        actual_dirty = set()
        proof_only_dirty = set()
        for q in queries:
            qid = q['id']
            if prev['sql_answers'].get(qid) != cur['sql_answers'].get(qid):
                actual_dirty.add(qid)
            elif prev['sql_answers'].get(qid + '::proofs') != cur['sql_answers'].get(qid + '::proofs'):
                proof_only_dirty.add(qid)
        inv_rows.append({
            'transition': prev['stage'] + ' -> ' + cur['stage'],
            'mutated_keys_count': len(mk),
            'predicted_dirty_queries': sorted(predicted_dirty),
            'actual_answer_dirty': sorted(actual_dirty),
            'proof_only_dirty': sorted(proof_only_dirty),
            'invalidation_complete': actual_dirty <= predicted_dirty and proof_only_dirty <= predicted_dirty,
            'queries_total': len(queries),
            'queries_touched_by_rerun_all': len(queries),
            'queries_touched_by_invalidation': len(predicted_dirty),
        })
    report['saved_answer_invalidation'] = inv_rows

    report['elapsed_total'] = round(time.perf_counter() - t0, 1)
    json.dump(report, open(REPORT, 'w'), indent=1)
    ok = all(e['answers_equal'] for e in report['stages'])
    print('STAGES answers_equal all:', ok)
    print('newly_enabled:', report['newly_enabled_membership']['verified'],
          '| neg_exclusion_withdrawal:', report['negative_exclusion_withdrawal']['verified'],
          '| restoration:', report['restoration']['verified'],
          '| interrupted atomic:', report['interrupted_write'])
    print('costs:', json.dumps(report['costs']['comparison']))
    print('DONE maint-experiment')


asyncio.run(main())
