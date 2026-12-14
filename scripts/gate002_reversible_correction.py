#!/usr/bin/env python3
"""Reversible-correction fixture v2.

Correctness revisions after review:
- Shared-origin duplicate insertion is labeled as such; it is NOT independent corroboration.
- Genuine independent-article corroboration for League comes from the Renaissance Man
  article (different QUEST document, same publication family) via filmography extraction.
- Every mutation stage is compared against a clean rebuild of the same stage on answers,
  status, changed proofs, AND canonical active evidence tuples (source/version/offset/quote),
  not merely final triples.
"""
import os
import asyncio
import json
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from selfgraph import SelfGraph
from selfgraph._serde import L_ENTITY
from selfgraph.ids import entity_id
from selfgraph.stores.hydradb import HydraDBStore
from witness_engine.extractors import FilmCreditExtractor
from witness_engine.maintenance import execute_collection, empty_overlay, maintenance_impact, Overlay
from witness_engine.sql_comparator import compare_indexed_sql

ROOT = Path(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002')
TOKEN = Path(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read_text().strip()
URI = 'bolt://127.0.0.1:17687'
NS = 'witness-correction-dev2'
DOCS = {562: 'Madame Curie (film)', 2223: 'A League of Their Own', 1560: 'Renaissance Man (film)'}


def load_docs():
    out = {}
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as zf:
        with zf.open('tmp/documents.jsonl') as f:
            for i, line in enumerate(f):
                if i in DOCS:
                    out[i] = json.loads(line)
                if i > max(DOCS):
                    break
    return out


def stripped_director(text):
    return text.replace('directed by Mervyn LeRoy and ', '', 1)


def stripped_league_director(text):
    return text.replace('Directed by Penny Marshall, ', '', 1)


def stripped_renaissance_filmography(text):
    return text.replace(
        "director Penny Marshall's previous films ''Big'' and ''A League of Their Own''",
        "the director's earlier work", 1)


async def make_graph(ns):
    store = HydraDBStore(URI, auth=('neo4j', TOKEN), database='default')
    graph = SelfGraph(store=store, extractor=FilmCreditExtractor(), namespace=ns)
    await graph.initialize()
    return graph


async def insert_text(graph, text, title, sid, shared_origin=None):
    md = {'extractor_source_id': sid, 'title': title, 'fixture': 'reversible-correction'}
    if shared_origin:
        md['shared_origin_with'] = shared_origin
        md['provenance_class'] = 'shared-origin-duplicate'
    else:
        md['provenance_class'] = 'independent-article'
    return await graph.insert.text(
        text, source_id=sid, replace_source=True, metadata=md
    )


def collections():
    mv = entity_id('Person', 'Mervyn LeRoy')
    po = entity_id('Person', 'Paul Osborn')
    pm = entity_id('Person', 'Penny Marshall')
    md = entity_id('Person', 'Madonna')
    return [
        {'collection_id': 'madame-directed-written', 'constraints': [
            {'clause_id': 'directed', 'seed_id': mv, 'predicate': 'DIRECTED', 'operator': 'and', 'group': 'main'},
            {'clause_id': 'written', 'seed_id': po, 'predicate': 'WROTE', 'operator': 'and', 'group': 'main'},
        ]},
        {'collection_id': 'mervyn-directed', 'constraints': [
            {'clause_id': 'directed', 'seed_id': mv, 'predicate': 'DIRECTED', 'operator': 'and', 'group': 'main'},
        ]},
        {'collection_id': 'league-directed-not-madonna', 'constraints': [
            {'clause_id': 'directed', 'seed_id': pm, 'predicate': 'DIRECTED', 'operator': 'and', 'group': 'main'},
            {'clause_id': 'not-directed', 'seed_id': md, 'predicate': 'DIRECTED', 'operator': 'not', 'group': 'main'},
        ]},
    ]


async def canonical_evidence(store, ns, film_id):
    rows = await store.match_edges(ns, from_label=L_ENTITY, to_label=L_ENTITY, to_id=film_id, current_only=True, limit=200)
    out = []
    for r in rows:
        evs = await store.match_edges(ns, from_label='Evidence', to_label=L_ENTITY, to_id=None, current_only=False, limit=0) if False else []
        out.append((r['from_id'], r['type'], r['to_id'], r['props'].get('id')))
    return sorted(out)


def evidence_canon(result):
    out = []
    for m in result['matches']:
        for p in m['proof_paths']:
            for s in p['steps']:
                for e in s['support']:
                    out.append((m['entity_id'], s['assertion_id'], e['evidence_id'], e.get('source_id'),
                                e.get('source_version'), e.get('start_offset'), e.get('end_offset'), e.get('quote')))
    return sorted(out, key=repr)


async def result_summary(store, ns):
    rows = []
    for c in collections():
        r = await execute_collection(store, ns, c, empty_overlay())
        rows.append({
            'collection_id': c['collection_id'], 'status': r['status'],
            'entities': [m['entity_id'] for m in r['matches']],
            'proof_assertions': sorted({s['assertion_id'] for m in r['matches'] for p in m['proof_paths'] for s in p['steps']}),
            'canonical_evidence': evidence_canon(r),
            'timing_ms': r['timing_ms'], 'dependency_count': len(r['dependencies']),
        })
    return rows


async def rebuild_compare(stage, source_texts):
    """Clean-rebuild the exact same stage in a fresh namespace and compare canonical answers+evidence."""
    ns = f'{NS}-rebuild-{stage}'
    g = await make_graph(ns)
    for sid, (idx, text) in source_texts.items():
        md = {'extractor_source_id': sid, 'title': DOCS[idx], 'fixture': 'reversible-correction'}
        await g.insert.text(text, source_id=sid, metadata=md)
    store = g.store
    rebuilt = await result_summary(store, ns)
    await g.close()
    return rebuilt


def compare_stage(live, rebuilt):
    mismatches = []
    for lrow in live:
        rrow = next((x for x in rebuilt if x['collection_id'] == lrow['collection_id']), None)
        if rrow is None:
            mismatches.append({'collection_id': lrow['collection_id'], 'issue': 'missing in rebuild'})
            continue
        for key in ('status', 'entities', 'proof_assertions', 'canonical_evidence'):
            if lrow[key] != rrow[key]:
                mismatches.append({'collection_id': lrow['collection_id'], 'key': key,
                                   'live_len': len(lrow[key]) if isinstance(lrow[key], list) else lrow[key],
                                   'rebuilt_len': len(rrow[key]) if isinstance(rrow[key], list) else rrow[key]})
    return mismatches


async def main():
    started = time.perf_counter()
    docs = load_docs()
    graph = await make_graph(NS)
    store = graph.store
    report = {'namespace': NS, 'extractor': FilmCreditExtractor.tier, 'stages': [], 'notes': [
        'catalog-duplicate-madame is the IDENTICAL text as catalog-primary-madame: a shared-origin duplicate stress test, NOT independent corroboration',
        'catalog-independent-renaissance is a different QUEST article (Renaissance Man) whose filmography passage independently supports Penny Marshall DIRECTED A League of Their Own',
    ]}
    stages_sources = {}

    r1 = await insert_text(graph, docs[562]['text'], DOCS[562], 'catalog-primary-madame')
    r2 = await insert_text(graph, docs[562]['text'], DOCS[562], 'catalog-duplicate-madame', shared_origin='catalog-primary-madame')
    r3 = await insert_text(graph, docs[2223]['text'], DOCS[2223], 'catalog-primary-league')
    r4 = await insert_text(graph, docs[1560]['text'], DOCS[1560], 'catalog-independent-renaissance')
    cur = {
        'catalog-primary-madame': (562, docs[562]['text']),
        'catalog-duplicate-madame': (562, docs[562]['text']),
        'catalog-primary-league': (2223, docs[2223]['text']),
        'catalog-independent-renaissance': (1560, docs[1560]['text']),
    }
    stages_sources['initial'] = dict(cur)
    live = await result_summary(store, NS)
    report['stages'].append({'stage': 'initial', 'insert_counts': [len(r.relations) for r in (r1, r2, r3, r4)], 'results': live})

    modified = stripped_director(docs[562]['text'])
    await insert_text(graph, modified, DOCS[562], 'catalog-primary-madame')
    cur['catalog-primary-madame'] = (562, modified)
    stages_sources['withdraw-primary'] = dict(cur)
    live = await result_summary(store, NS)
    report['stages'].append({'stage': 'withdraw-primary', 'results': live})

    await insert_text(graph, modified, DOCS[562], 'catalog-duplicate-madame', shared_origin='catalog-primary-madame')
    cur['catalog-duplicate-madame'] = (562, modified)
    stages_sources['withdraw-duplicate'] = dict(cur)
    live = await result_summary(store, NS)
    report['stages'].append({'stage': 'withdraw-duplicate-shared-origin', 'results': live,
                             'note': 'both copies shared one origin; withdrawing both correctly leaves no support'})

    await insert_text(graph, docs[562]['text'], DOCS[562], 'catalog-primary-madame')
    cur['catalog-primary-madame'] = (562, docs[562]['text'])
    stages_sources['restore-primary'] = dict(cur)
    live = await result_summary(store, NS)
    report['stages'].append({'stage': 'restore-primary', 'results': live})

    # League line of stages: withdraw the primary credit while the independent article survives,
    # then withdraw the independent support (catalog-empty), then restore both.
    stripped_league = stripped_league_director(docs[2223]['text'])
    assert stripped_league != docs[2223]['text']
    await insert_text(graph, stripped_league, DOCS[2223], 'catalog-primary-league')
    cur['catalog-primary-league'] = (2223, stripped_league)
    stages_sources['withdraw-league-primary'] = dict(cur)
    live = await result_summary(store, NS)
    report['stages'].append({'stage': 'withdraw-league-primary', 'results': live,
                             'expectation': 'league membership RETAINED via catalog-independent-renaissance filmography evidence; proof changed'})

    stripped_ren = stripped_renaissance_filmography(docs[1560]['text'])
    assert stripped_ren != docs[1560]['text']
    await insert_text(graph, stripped_ren, DOCS[1560], 'catalog-independent-renaissance')
    cur['catalog-independent-renaissance'] = (1560, stripped_ren)
    stages_sources['withdraw-league-independent'] = dict(cur)
    live = await result_summary(store, NS)
    report['stages'].append({'stage': 'withdraw-league-independent', 'results': live,
                             'note': 'catalog-negative: demonstrates maintenance mechanics and empty-catalog consequence; it is NOT evidence about the real-world credit, which external sources still attest'})

    await insert_text(graph, docs[2223]['text'], DOCS[2223], 'catalog-primary-league')
    cur['catalog-primary-league'] = (2223, docs[2223]['text'])
    await insert_text(graph, docs[1560]['text'], DOCS[1560], 'catalog-independent-renaissance')
    cur['catalog-independent-renaissance'] = (1560, docs[1560]['text'])
    stages_sources['restore-league-both'] = dict(cur)
    live = await result_summary(store, NS)
    report['stages'].append({'stage': 'restore-league-both', 'results': live,
                             'expectation': 'restoration from empty: league returns with both primary and independent evidence'})

    # per-stage clean-rebuild comparison on answers, status, proofs AND canonical evidence
    rebuild_report = {}
    all_ok = True
    for stage, srcs in stages_sources.items():
        rebuilt = await rebuild_compare(stage, srcs)
        live_stage = next(x['results'] for x in report['stages'] if x['stage'] == stage or (stage == 'withdraw-duplicate' and x['stage'] == 'withdraw-duplicate-shared-origin'))
        mm = compare_stage(live_stage, rebuilt)
        rebuild_report[stage] = {'mismatches': mm, 'equivalent': not mm}
        all_ok = all_ok and not mm
    report['fresh_rebuild_per_stage'] = rebuild_report
    report['fresh_rebuild_equivalent'] = all_ok

    # maintenance impact + undo replay verification
    coll = collections()
    league_assertions = []
    r = await execute_collection(store, NS, coll[2], empty_overlay())
    for m in r['matches']:
        for p in m['proof_paths']:
            for s in p['steps']:
                if s['predicate'] == 'DIRECTED':
                    league_assertions.append((s['assertion_id'], [e['evidence_id'] for e in s['support']]))
    impact_overlay = Overlay(overlay_id='impact-test')
    primary_only = [eid for aid, evs in league_assertions for eid in evs if len(evs) > 1]
    if league_assertions:
        aid, evs = league_assertions[0]
        impact_overlay.withdrawn_evidence.update(evs[:1])
    impact = await maintenance_impact(store, NS, coll, impact_overlay)
    report['maintenance_impact'] = {
        'affected': len(impact['affected']), 'skipped': impact['skipped_collections'],
        'rerun_all_equivalent': impact['rerun_all_equivalent'],
        'work_saved': impact['work_saved'],
        'lost_counts': [len(a['difference']['lost']) for a in impact['affected']],
        'proof_changed_counts': [len(a['difference']['proof_changed']) for a in impact['affected']],
        'what_brings_lost_back': [a['what_brings_lost_back'] for a in impact['affected']],
    }
    before_sql = [await execute_collection(store, NS, c, empty_overlay()) for c in coll]
    after_sql = [await execute_collection(store, NS, c, impact_overlay) for c in coll]
    sql = await compare_indexed_sql(store, NS, coll, before_sql, after_sql, impact_overlay)
    report['sql_comparison'] = sql
    report['seconds'] = time.perf_counter() - started
    out = ROOT / 'reversible-correction-report.json'
    out.write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps({'stages': len(report['stages']), 'fresh_rebuild_equivalent': all_ok,
                      'sql_equal': sql.get('indexed_sql_equal'), 'seconds': report['seconds'],
                      'impact_affected': report['maintenance_impact']['affected']}))
    await graph.close()

asyncio.run(main())
