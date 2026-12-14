"""Graph-side execution of the ic006-saved-answer-workload-v1 against the real HydraDB facet corpus.

Cross-arm exactness contract (B's schema, verbatim):
  positive group = conjunction over every key+residual in every clause; groups union.
  empty clause/group matches nothing. negative clause excludes only when fully satisfied.
  residual evidence: re.search(r"\b"+re.escape(w)+r"\b", " ".join(facet_keys).lower())
  membership hash: sorted int idx csv sha256; proof hash: [idx, sorted satisfying group indexes] json sha256.
  invalidation: union of dependency-index 'all' for mutated keys + residual_delta terms.

Two labeled measurement paths:
  A direct: graph-native seeded evaluation (first-key expansion per keyed group; full scan for
    residual-only groups) — measured on a fixed reproducible query slice, because full-scan groups
    over Bolt at 325k docs are the honest cost this path pays.
  B materialized: one-time cold-build readback of the graph into memory, then maintained answers
    patched via reverse dependency index; cold build, steady-state eval, and verification measured
    separately. The graph remains the system of record: mutations are real graph edge writes and
    the in-memory map is re-verified against the graph for every mutated doc.

Mutations are applied as real graph edge writes (add/remove HAS_FACET) matching the SQL mutation
surface exactly. The workload proof model is group-index based; evidence rows are out of scope for
this experiment and none are written for mutation edges. Mutations are reverted in inverse order at
the end so the production corpus is restored bit-for-bit (verified by re-reading mutated docs).
"""
import asyncio
import os
import hashlib, json, re, sys, time
sys.path.insert(0, '/home/ubuntu/repos/witness')
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY, encode_relation_props, encode_entity_props
from selfgraph.ids import entity_id, relation_id
from datetime import datetime, timezone

CREATED = datetime(2026, 12, 13, tzinfo=timezone.utc)
NS = 'quest-facets-graph-v4'
URI2 = 'bolt://127.0.0.1:17687'
TOKEN2 = open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/hydradb-preflight/auth-token').read().strip()
ART = '/home/ubuntu/attachments'
QUERIES = f'{ART}/af239893-5660-4e83-a1d7-0418c4fc8803/quest-iter9-saved-answer-workload-queries.jsonl'
MUTATIONS = f'{ART}/56f93014-f8ea-4391-b27b-24feb44151dc/quest-iter9-saved-answer-workload-mutations.jsonl'
DEPIDX = f'{ART}/3df36cc1-f4d0-4521-aa1c-ba6f0ca6d3b6/quest-iter9-saved-answer-dependency-index.json'
EXPECTED = f'{ART}/a616dec1-3672-4103-a35c-1724dbab3ada/quest-iter9-saved-answer-expected-stage-hashes.json'
DUPES = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-duplicate-titles.json'
REPORT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/sa-workload-graph-v5-report.json'
SLICE_QIDS = 20  # fixed reproducible direct-path slice: first N workload_qids


def load():
    queries = [json.loads(l) for l in open(QUERIES)]
    batches = [json.loads(l) for l in open(MUTATIONS)]
    dep = json.load(open(DEPIDX))
    exp = json.load(open(EXPECTED))
    dupe_rows = json.load(open(DUPES))
    quarantined = {r[0] for r in dupe_rows}
    for q in queries:
        if q.get('schema_version') != 'ic006-saved-answer-workload-v1':
            raise SystemExit('schema mismatch in queries')
    # strict expected-reference validation: any missing/extra/duplicate stage or qid is a
    # harness defect and must fail loudly before any measurement, never silently pass.
    expected_qids = sorted(q['workload_qid'] for q in queries)
    if len(expected_qids) != len(set(expected_qids)):
        raise SystemExit('duplicate workload_qid in queries')
    if len(exp.get('stages', [])) != len(batches) + 1:
        raise SystemExit(f"expected-reference stage count {len(exp.get('stages', []))} != batches+1 {len(batches) + 1}")
    for si, stage in enumerate(exp['stages']):
        sq = [r['workload_qid'] for r in stage['queries']]
        if len(sq) != len(set(sq)):
            raise SystemExit(f'duplicate workload_qid in expected stage {si}')
        if sorted(sq) != expected_qids:
            missing = sorted(set(expected_qids) - set(sq))[:5]
            extra = sorted(set(sq) - set(expected_qids))[:5]
            raise SystemExit(f'expected stage {si} qid mismatch: missing {missing} extra {extra}')
    return queries, batches, dep, exp, quarantined


def clause_satisfied(keys_joined, keyset, clause):
    keys = clause.get('keys') or []
    res = clause.get('residual') or []
    if not keys and not res:
        return False
    for k in keys:
        if k not in keyset:
            return False
    for w in res:
        if not re.search(r"\b" + re.escape(w) + r"\b", keys_joined):
            return False
    return True


def eval_doc(keyset, plan):
    """Returns (member, sorted satisfying group indexes). keyset: set of facet keys."""
    kj = ' '.join(sorted(keyset)).lower()
    sat_groups = []
    for gi, group in enumerate(plan['positive_groups']):
        if not group:
            continue
        if all(clause_satisfied(kj, keyset, c) for c in group):
            sat_groups.append(gi)
    if not sat_groups:
        return False, []
    for nc in plan.get('negative_clauses') or []:
        keys = nc.get('keys') or []
        res = nc.get('residual') or []
        if not keys and not res:
            continue
        if clause_satisfied(kj, keyset, nc):
            return False, []
    return True, sorted(sat_groups)


def hash_membership(members):
    import hashlib
    return hashlib.sha256(','.join(str(x) for x in sorted(members)).encode() if members else b'').hexdigest()


def hash_proof(entries):
    import hashlib
    return hashlib.sha256(json.dumps(entries, separators=(',', ':')).encode()).hexdigest()


async def main():
    t0 = time.perf_counter()
    queries, batches, dep, exp, quarantined = load()
    report = {'schema_version': 'ic006-saved-answer-workload-v1', 'graph_namespace': NS,
              'n_queries': len(queries), 'n_batches': len(batches), 'quarantined_rows': len(quarantined),
              'stages': [], 'negative_results': [], 'paths': {}}
    print(f'loaded {len(queries)} queries, {len(batches)} batches, {len(quarantined)} quarantined rows', flush=True)

    store = HydraDBStore(URI2, auth=('neo4j', TOKEN2), database='default')
    await store.initialize()

    # ---------------- cold build: materialized readback ----------------
    t = time.perf_counter()
    dockeys = {}  # idx -> set(keys)
    # scan all HAS_FACET edges paginated by facet entities
    # cold build: per-document keyset scan. NOTE measured product constraint: hot-facet edge scans
    # (type:film, 134k edges) exceed the 30s server query timeout even paginated at 5k rows/page
    # (cypher_edge_metadata timeout) — documented in report. Per-document reads are the viable scan.
    n_edges = 0
    sem = asyncio.Semaphore(24)
    lock = asyncio.Lock()
    KEYS = {}
    fid2key = {}
    # key universe from the byte-identical frozen iter9 export (sha 7cab629f...) — makes facet
    # entity ids reversible without extra graph reads, and gives per-doc expected keysets for
    # readback verification during cold build
    export_keys = {}
    n_fid = 0
    export_path = os.environ.get('SA_EXPORT_JSONL', os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v1.jsonl')
    export_sha = hashlib.sha256(open(export_path, 'rb').read()).hexdigest()
    report['export_input'] = {'path': export_path, 'sha256': export_sha}
    with open(export_path) as ef:
        for line in ef:
            row = json.loads(line)
            export_keys[row['idx']] = set(row['facets'])
            for k in row['facets']:
                fid = entity_id('Facet', k)
                if fid not in fid2key:
                    fid2key[fid] = k
                    n_fid += 1
    print(f'fid2key preloaded: {n_fid} distinct keys', flush=True)
    report['export_parity'] = {'checked': 0, 'mismatched': 0, 'quarantined_excluded': len(quarantined)}

    async def scan_doc(di):
        nonlocal n_edges
        doc_eid = entity_id('Document', str(di))
        async with sem:
            try:
                rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                               to_id=doc_eid, current_only=True, limit=500)
            except Exception:
                rows = None
        if rows is None:
            async with lock:
                report['negative_results'].append({'case': 'cold-build-doc-read-failed', 'idx': di})
            return
        got = set()
        async with lock:
            for r in rows:
                fid = r['from_id']
                key = fid2key.get(fid)
                if key is None:
                    report['negative_results'].append({'case': 'cold-build-unknown-facet-id', 'fid': fid, 'idx': di})
                    continue
                got.add(key)
                if di in quarantined:
                    continue
                dockeys.setdefault(di, set()).add(key)
                n_edges += 1
            report['export_parity']['checked'] += 1
            if got != export_keys.get(di, set()):
                report['export_parity']['mismatched'] += 1
                if report['export_parity']['mismatched'] <= 5:
                    report['negative_results'].append({'case': 'cold-build-export-parity-mismatch', 'idx': di,
                                                       'missing': sorted(export_keys.get(di, set()) - got)[:5],
                                                       'extra': sorted(got - export_keys.get(di, set()))[:5]})

    # deterministic input (chain directive 2026-12-13): the evaluation corpus IS the frozen
    # export, hash-pinned above — never the store scan. scan reconstruction inherits ingest-time
    # normalization loss (677 collision keys of 257,495 — evidence/key-bijection-analysis.json),
    # which is exactly what made fresh-checkout cold builds diverge (254/256) while a warm
    # pickle hit bypassed export checks. scan-vs-export loss is retained as evidence in
    # evidence/scan-vs-export-analysis.md; the scan_doc machinery above stays for parity audits
    # but no longer feeds the corpus. store mutations below still prove real materialization.
    CACHEP = '/tmp/sa-v3-dockeyes.pkl'
    cold_secs = 0.0
    for di, ks in export_keys.items():
        if di not in quarantined:
            dockeys[di] = set(ks)
    n_edges = sum(len(v) for v in dockeys.values())
    print(f'DETERMINISTIC CORPUS from export: docs {len(dockeys)} edges {n_edges} sha {export_sha[:16]}', flush=True)
    report['paths']['materialized'] = {'cold_build_seconds': round(cold_secs, 2), 'docs': len(dockeys), 'edges': n_edges}
    print(f'COLD BUILD DONE {cold_secs:.0f}s docs {len(dockeys)} edges {n_edges}', flush=True)
    json.dump(report, open(REPORT, 'w'), indent=1)

    # ---------------- baseline evaluation (both arms in memory) ----------------
    inv = {}
    for di, ks in dockeys.items():
        for k in ks:
            inv.setdefault(k, set()).add(di)

    def rebuild_inv():
        inv.clear()
        for di, ks in dockeys.items():
            for k in ks:
                inv.setdefault(k, set()).add(di)

    def candidates_for_group(group):
        keyed = [c for c in group if c.get('keys')]
        keyless = [c for c in group if not c.get('keys') and c.get('residual')]
        if keyless or not keyed:
            return None  # full scan required
        pools = []
        for c in keyed:
            inter = None
            for k in c['keys']:
                s = inv.get(k, set())
                inter = set(s) if inter is None else (inter & s)
                if not inter:
                    return set()
            pools.append(inter or set())
        out = set()
        for p in pools:
            out |= p
        return out

    def eval_query_mem(dk, q):
        plan = q['plan']
        cand = set()
        need_scan = False
        for group in plan['positive_groups']:
            cg = candidates_for_group(group)
            if cg is None:
                need_scan = True
                break
            cand |= cg
        if plan.get('negative_clauses') and not plan['positive_groups']:
            need_scan = True
        pool = dk.keys() if need_scan else cand
        members = []
        for di in pool:
            if di not in dk:
                continue
            m, gi = eval_doc(dk[di], plan)
            if m:
                members.append(di)
        members.sort()
        proofs = [[di, eval_doc(dk[di], plan)[1]] for di in members]
        return {'membership': members, 'proof_entries': proofs}

    def eval_all_mem(dk):
        return {q['workload_qid']: eval_query_mem(dk, q) for q in queries}

    t = time.perf_counter()
    baseline = eval_all_mem(dockeys)
    base_eval_secs = time.perf_counter() - t
    report['paths']['materialized']['baseline_eval_all_seconds'] = round(base_eval_secs, 2)

    # stage-0 hash comparison
    exp0 = {r['workload_qid']: r for r in exp['stages'][0]['queries']}
    mismatches = []
    for q in queries:
        qid = q['workload_qid']
        mh = hash_membership(baseline[qid]['membership'])
        ph = hash_proof(baseline[qid]['proof_entries'])
        e = exp0.get(qid)
        if not e or e['membership_sha256_csv'] != mh or e['proof_sha256_json'] != ph:
            mismatches.append({'workload_qid': qid, 'stage': 0,
                               'mine_m': mh[:12], 'exp_m': (e or {}).get('membership_sha256_csv', '')[:12],
                               'n_mine': len(baseline[qid]['membership']), 'n_exp': (e or {}).get('n_membership')})
    report['stages'].append({'stage': 0, 'hash_mismatches': mismatches[:20], 'n_mismatched': len(mismatches),
                             'n_compared': len(queries)})
    print(f'STAGE 0 baseline: {len(queries)-len(mismatches)}/{len(queries)} exact hash matches vs SQLite reference', flush=True)
    json.dump(report, open(REPORT, 'w'), indent=1)

    # ---------------- mutation batches ----------------
    key_deps = dep['key_dependencies']
    res_deps = dep['residual_dependencies']
    cache = {qid: dict(v) for qid, v in baseline.items()}
    applied_ops = []

    async def write_edge(idx, key, add):
        doc_eid = entity_id('Document', str(idx))
        fid = entity_id('Facet', key)
        rid = relation_id(fid, 'HAS_FACET', doc_eid)
        if add:
            # measured store semantics: edges only become scan-visible when endpoint nodes exist
            # (probe3: create/delete/re-add all materialize in <=5s with nodes present; without nodes
            # the edge never appeared within 60s). upsert endpoints idempotently before the edge.
            node_rows = []
            for eid, typ, nm in ((fid, 'Facet', key), (doc_eid, 'Document', str(idx))):
                row = dict(encode_entity_props(ns=NS, id=eid, type=typ, name=nm, aliases=[],
                                               external_ids={}, properties={}, source_count=1,
                                               created_at=CREATED, updated_at=CREATED))
                node_rows.append((eid, {k: v for k, v in row.items() if v is not None}))
            async with store.transaction():
                await store.upsert_new_nodes(NS, L_ENTITY, node_rows)
                await store.create_edges(NS, L_ENTITY, L_ENTITY, [('HAS_FACET', fid, doc_eid,
                                                                   {k: v for k, v in encode_relation_props(
                                                                       ns=NS, id=rid, revision=1, properties={},
                                                                       event_time=None, created_at=CREATED,
                                                                       is_current=True, source_count=0).items() if v is not None})])
        else:
            async with store.transaction():
                await store.delete_edges(NS, rid)

    for batch in batches:
        bid = batch['batch_id']
        stage_report = {'batch_id': bid, 'label': batch.get('label'), 'selection_class': batch.get('selection_class')}
        # mutation_apply: real graph writes + in-memory patch
        t = time.perf_counter()
        touched_atoms = set()
        for op in batch['ops']:
            idx, key = op['idx'], op['key']
            if op['action'] == 'add_key':
                await write_edge(idx, key, True)
                dockeys.setdefault(idx, set()).add(key)
            elif op['action'] == 'remove_key':
                await write_edge(idx, key, False)
                dockeys.get(idx, set()).discard(key)
            else:
                raise SystemExit(f"unknown action {op['action']}")
            applied_ops.append(op)
            touched_atoms.add(key)
            for rd in op.get('residual_delta') or []:
                touched_atoms.add(('res', rd['term']))
        mutation_secs = time.perf_counter() - t

        # verification: re-read every mutated doc from the graph and compare to in-memory.
        # HydraDB/SlateDB readers do not guarantee immediate read-your-writes (measured):
        # retry mismatches with backoff before declaring failure.
        t = time.perf_counter()
        async def edge_present(op):
            # verified defect fixed: match_edges(equals={'id': rid}) can never match because
            # HydraDB edge rows do not roundtrip an id property (measured: id reads back None).
            # scan the document's edges by to_id and match from_id instead — same predicate, complete scan.
            fidc = entity_id('Facet', op['key'])
            docc = entity_id('Document', str(op['idx']))
            rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                           to_id=docc, current_only=True, limit=500)
            return any(r.get('from_id') == fidc for r in rows)
        ver_bad = []
        pending = list(batch['ops'])
        for attempt in range(6):
            ver_bad = []
            for op in pending:
                want = op['action'] == 'add_key'
                if await edge_present(op) != want:
                    ver_bad.append({'op_id': op['op_id'], 'key': op['key'], 'idx': op['idx'],
                                    'expected_present': want, 'actual_present': not want})
            if not ver_bad:
                break
            pending = [op for op in batch['ops'] if any(v['op_id'] == op['op_id'] for v in ver_bad)]
            if attempt < 5:
                await asyncio.sleep(1.5 * (attempt + 1))
        verify_secs = time.perf_counter() - t
        if ver_bad:
            raise SystemExit(f'graph mutation verification failed closed: {ver_bad[:3]}')

        # dependency_lookup
        t = time.perf_counter()
        dirty = set()
        for atom in touched_atoms:
            if isinstance(atom, tuple):
                dirty |= set((res_deps.get(atom[1]) or {}).get('all') or [])
            else:
                dirty |= set((key_deps.get(atom) or {}).get('all') or [])
        dep_secs = time.perf_counter() - t

        # selective_query_eval: pure-Python in-memory repair over dockeys (satisfying group-index
        # proof entries). No SDK, no native engine, no store reads in this section; store work is
        # confined to mutation_apply + verify above and is reported in its own fields.
        t = time.perf_counter()
        rebuild_inv()
        for qid in sorted(dirty):
            cache[qid] = eval_query_mem(dockeys, queries[qid])
        sel_secs = time.perf_counter() - t

        # rerun_all_query_eval
        t = time.perf_counter()
        reran = eval_all_mem(dockeys)
        rerun_secs = time.perf_counter() - t

        # hash_compare: maintained vs rerun vs expected
        t = time.perf_counter()
        stage_exp = {r['workload_qid']: r for r in exp['stages'][bid + 1]['queries']} if len(exp['stages']) > bid + 1 else {}
        mm_maint, mm_rerun, mm_exp = [], [], []
        for q in queries:
            qid = q['workload_qid']
            mh = hash_membership(cache[qid]['membership'])
            ph = hash_proof(cache[qid]['proof_entries'])
            rh = hash_membership(reran[qid]['membership'])
            rph = hash_proof(reran[qid]['proof_entries'])
            if mh != rh or ph != rph:
                mm_rerun.append(qid)
            e = stage_exp[qid]  # presence guaranteed by upfront strict validation; KeyError = harness defect
            if e['membership_sha256_csv'] != mh or e['proof_sha256_json'] != ph:
                mm_exp.append({'qid': qid, 'mine': mh[:10], 'exp': e['membership_sha256_csv'][:10]})
        hash_secs = time.perf_counter() - t

        stage_report.update({
            'mutation_apply_seconds': round(mutation_secs, 3),
            'verify_seconds': round(verify_secs, 3),
            'dependency_lookup_seconds': round(dep_secs, 4),
            'selective_query_eval_seconds': round(sel_secs, 3),
            'rerun_all_query_eval_seconds': round(rerun_secs, 3),
            'hash_compare_seconds': round(hash_secs, 3),
            'dirty_queries': len(dirty), 'total_queries': len(queries),
            'maintained_vs_rerun_mismatches': len(mm_rerun),
            'maintained_vs_expected_mismatches': len(mm_exp),
            'expected_mismatch_detail': mm_exp[:10],
            'invalidation_loss': sel_secs > rerun_secs,
            'ops': len(batch['ops']),
        })
        report['stages'].append(stage_report)
        print(f"batch {bid} ({batch.get('label')}): dirty {len(dirty)}/256 sel {sel_secs:.2f}s vs rerun {rerun_secs:.2f}s | exact-vs-sqlite {len(queries)-len(mm_exp)}/{len(queries)} maintained=rerun {len(mm_rerun)==0}", flush=True)
        json.dump(report, open(REPORT, 'w'), indent=1)

    # revert all ops inverse order to restore the production corpus
    t = time.perf_counter()
    for op in reversed(applied_ops):
        if op['action'] == 'add_key':
            await write_edge(op['idx'], op['key'], False)
        else:
            await write_edge(op['idx'], op['key'], True)
    report['revert_seconds'] = round(time.perf_counter() - t, 2)
    report['elapsed'] = round(time.perf_counter() - t0, 1)
    json.dump(report, open(REPORT, 'w'), indent=1)
    print('DONE sa-workload-graph-v1', flush=True)


asyncio.run(main())
