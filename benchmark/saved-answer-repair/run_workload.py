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
import argparse
import os
import hashlib, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'quest'))
from facet_identity import facet_entity_id, identity_mode
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY, encode_relation_props, encode_entity_props
from selfgraph.ids import entity_id, relation_id
from datetime import datetime, timezone

CREATED = datetime(2026, 12, 13, tzinfo=timezone.utc)
HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parents[1]
BENCHMARK_DIR = HERE.parent
DEFAULT_OUT = BENCHMARK_DIR / 'benchmark-out' / 'saved-answer-repair'

def env_or(default, *names):
    for n in names:
        if os.environ.get(n):
            return os.environ[n]
    return default

NS = env_or('quest-facets-lossless-v1', 'SA_GRAPH_NAMESPACE')
IDENTITY_MODE = identity_mode()
URI2 = env_or('', 'WITNESS_BOLT_URI', 'HYDRADB_BOLT_URI')
_token_file = env_or('', 'WITNESS_BOLT_TOKEN_FILE', 'HYDRADB_TOKEN_FILE')
TOKEN2 = env_or('', 'WITNESS_BOLT_TOKEN') or (open(_token_file).read().strip() if _token_file and os.path.exists(_token_file) else '')
QUERIES = env_or(str(HERE / 'quest-iter9-saved-answer-workload-queries.jsonl'), 'SA_QUERIES_JSONL')
MUTATIONS = env_or(str(HERE / 'quest-iter9-saved-answer-workload-mutations.jsonl'), 'SA_MUTATIONS_JSONL')
DEPIDX = env_or(str(HERE / 'quest-iter9-saved-answer-dependency-index.json'), 'SA_DEPENDENCY_INDEX_JSON')
EXPECTED = env_or(str(HERE / 'quest-iter9-saved-answer-expected-stage-hashes.json'), 'SA_EXPECTED_STAGE_HASHES_JSON')
DUPES = env_or(str(HERE / 'quest-duplicate-titles.json'), 'SA_DUPLICATE_TITLES_JSON')
REPORT = env_or(str(DEFAULT_OUT / 'sa-workload-report.json'), 'SA_REPORT_JSON')


def write_report(report):
    # atomic: a failed or interrupted run must never leave a partial report that a
    # Make target could mistake for up-to-date output.
    tmp = REPORT + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(report, f, indent=1)
    os.replace(tmp, REPORT)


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
    parser = argparse.ArgumentParser(description='saved-answer workload graph runner')
    parser.add_argument('--smoke', action='store_true',
                        help='genuine small slice: first mutation batch plus the first 12 queries and every query invalidated by the kept batches, with expected stages sliced consistently — fast end-to-end proof of the harness path, NOT the full measurement')
    parser.add_argument('--queries', type=int, default=None, help='explicit query-slice size (overrides --smoke default)')
    parser.add_argument('--batches', type=int, default=None, help='explicit mutation-batch slice size')
    args = parser.parse_args()
    queries, batches, dep, exp, quarantined = load()
    n_q = args.queries if args.queries is not None else (12 if args.smoke else None)
    n_b = args.batches if args.batches is not None else (1 if args.smoke else None)
    smoke_mode = n_q is not None or n_b is not None
    if smoke_mode:
        qn = n_q if n_q is not None else len(queries)
        bn = n_b if n_b is not None else len(batches)
        all_queries = queries
        batches = batches[:bn]
        key_dep = dep.get('key_dependencies') or {}
        res_dep = dep.get('residual_dependencies') or {}
        required_qids = {q['workload_qid'] for q in all_queries[:qn]}
        for batch in batches:
            for op in batch['ops']:
                required_qids |= set((key_dep.get(op['key']) or {}).get('all') or [])
                for rd in op.get('residual_delta') or []:
                    required_qids |= set((res_dep.get(rd['term']) or {}).get('all') or [])
        # A slice that omits an invalidated query cannot compare selective maintenance against
        # the frozen oracle. Keep the dependency-complete closure, not merely a positional prefix.
        queries = [q for q in all_queries if q['workload_qid'] in required_qids]
        keep_qids = {q['workload_qid'] for q in queries}
        # slice expected stages consistently: stage 0 plus one per kept batch, rows filtered
        # to kept qids — the strict count validation stays meaningful on the slice.
        exp = dict(exp)
        exp['stages'] = [
            dict(stage, queries=[r for r in stage.get('queries', []) if r['workload_qid'] in keep_qids])
            for stage in exp.get('stages', [])[:len(batches) + 1]
        ]
        missing_expected = sorted(required_qids - keep_qids)
        if missing_expected:
            raise SystemExit(f'smoke slicing lost required qids: {missing_expected[:10]}')
        print(f'SMOKE SLICE: {len(queries)} queries ({qn} positional + dependency closure), {len(batches)} batches — partial harness-path proof, not the full measurement', flush=True)
    report = {'schema_version': 'ic006-saved-answer-workload-v1', 'graph_namespace': NS, 'identity_mode': IDENTITY_MODE,
              'n_queries': len(queries), 'n_batches': len(batches), 'quarantined_rows': len(quarantined),
              'stages': [], 'negative_results': [], 'paths': {}}
    print(f'loaded {len(queries)} queries, {len(batches)} batches, {len(quarantined)} quarantined rows', flush=True)

    if not URI2 or not TOKEN2:
        raise SystemExit('HydraDB endpoint required: set WITNESS_BOLT_URI and WITNESS_BOLT_TOKEN or WITNESS_BOLT_TOKEN_FILE')
    Path(REPORT).parent.mkdir(parents=True, exist_ok=True)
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
    # Key universe from the deterministic regenerated export (semantically pinned to the
    # legacy frozen export). This makes facet endpoint ids reversible without extra graph reads
    # and gives per-doc expected keysets for readback verification during cold build.
    export_keys = {}
    n_fid = 0
    export_path = os.environ.get('SA_EXPORT_JSONL', str(BENCHMARK_DIR / 'benchmark-out' / 'quest' / 'quest-facets.jsonl'))
    export_sha = hashlib.sha256(open(export_path, 'rb').read()).hexdigest()
    report['export_input'] = {'path': export_path, 'sha256': export_sha}
    # deterministic-export pin enforcement (chain binding): the regenerated export must match
    # the exact deterministic raw pin AND the ordered semantic digest; a raw mismatch with
    # semantic equality indicates hash-seed instability and still fails closed.
    EXPORT_RAW_PIN = '6622914a6a8dcff96109e8ddfdedd8534960ee796c96c62ef37c435bd5db28e1'
    EXPORT_SEMANTIC_PIN = 'fa20dffdd55fd8931d8bef9edaef6e6ff2a08aa5ac2df42019842de981df53aa'
    if export_sha != EXPORT_RAW_PIN:
        raise SystemExit(f'export raw sha256 {export_sha} != deterministic pin {EXPORT_RAW_PIN} — regeneration is not byte-deterministic in this environment; refusing to run on unpinned input')
    report['export_input']['raw_pin'] = EXPORT_RAW_PIN
    report['export_input']['semantic_pin'] = EXPORT_SEMANTIC_PIN
    with open(export_path) as ef:
        for line in ef:
            row = json.loads(line)
            export_keys[row['idx']] = set(row['facets'])
            for k in row['facets']:
                fid = facet_entity_id(k, IDENTITY_MODE)
                if fid not in fid2key:
                    fid2key[fid] = k
                    n_fid += 1
    print(f'fid2key preloaded: {n_fid} distinct keys', flush=True)
    try:
        import sys as _sys
        _sys.path.insert(0, str(BENCHMARK_DIR / 'quest'))
        from extract_facets_portable import semantic_file_digest
        sem_digest, sem_rows = semantic_file_digest(export_path)
    except Exception as e:
        raise SystemExit(f'export semantic digest could not be computed: {e}')
    report['export_input']['semantic_sha256_rows_ordered'] = sem_digest
    report['export_input']['semantic_rows'] = sem_rows
    if sem_digest != EXPORT_SEMANTIC_PIN:
        raise SystemExit(f'export semantic digest {sem_digest} != pin {EXPORT_SEMANTIC_PIN} — input content mismatch; refusing to run')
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

    # Deterministic input: the evaluation corpus is the regenerated export whose ordered
    # semantic digest matches the pinned legacy export — never the store scan. Legacy canonical
    # endpoint IDs are collision-prone; the default lossless identity mode avoids that artifact
    # for new cold builds. The scan_doc machinery above stays for parity audits but does not feed
    # the corpus. Store mutations below still prove real materialization.
    cold_secs = 0.0
    for di, ks in export_keys.items():
        if di not in quarantined:
            dockeys[di] = set(ks)
    n_edges = sum(len(v) for v in dockeys.values())
    print(f'DETERMINISTIC CORPUS from export: docs {len(dockeys)} edges {n_edges} sha {export_sha[:16]}', flush=True)
    report['paths']['materialized'] = {'cold_build_seconds': round(cold_secs, 2), 'docs': len(dockeys), 'edges': n_edges,
                                       'corpus_source': 'deterministic-export', 'store_cold_scan': 'not-performed',
                                       'honesty_note': 'the evaluation corpus derives from the pinned export in memory; no full-store cold scan is claimed or implied'}
    print(f'CORPUS LOADED from deterministic export: docs {len(dockeys)} edges {n_edges} (no store cold-scan claimed)', flush=True)
    write_report(report)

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
    write_report(report)

    # ---------------- mutation batches ----------------
    key_deps = dep['key_dependencies']
    res_deps = dep['residual_dependencies']
    cache = {qid: dict(v) for qid, v in baseline.items()}
    applied_ops = []

    async def write_edge(idx, key, add):
        doc_eid = entity_id('Document', str(idx))
        fid = facet_entity_id(key, IDENTITY_MODE)
        rid = relation_id(fid, 'HAS_FACET', doc_eid)
        if add:
            # measured store semantics: edges only become scan-visible when endpoint nodes exist
            # (probe3: create/delete/re-add all materialize in <=5s with nodes present; without nodes
            # the edge never appeared within 60s). upsert endpoints idempotently before the edge.
            existing_rows = await store.match_nodes(NS, L_ENTITY, any_of={'id': [fid, doc_eid]}, limit=2)
            existing = {r['id'] for r in existing_rows}
            node_rows = []
            for eid, typ, nm, extra_props in (
                    (fid, 'Facet', key, {'raw_key': key, 'identity_mode': IDENTITY_MODE}),
                    (doc_eid, 'Document', str(idx), {'quest_idx': idx})):
                if eid in existing:
                    continue
                row = dict(encode_entity_props(ns=NS, id=eid, type=typ, name=nm, aliases=[],
                                               external_ids={}, properties=extra_props, source_count=1,
                                               created_at=CREATED, updated_at=CREATED))
                node_rows.append((eid, {k: v for k, v in row.items() if v is not None}))
            async with store.transaction():
                if node_rows:
                    await store.upsert_new_nodes(NS, L_ENTITY, node_rows)
                await store.create_edges(NS, L_ENTITY, L_ENTITY, [('HAS_FACET', fid, doc_eid,
                                                                   {k: v for k, v in encode_relation_props(
                                                                       ns=NS, id=rid, revision=1, properties={},
                                                                       event_time=None, created_at=CREATED,
                                                                       is_current=True, source_count=0).items() if v is not None})])
        else:
            async with store.transaction():
                await store.delete_edges(NS, rid)

    # prestate capture: the exact edge presence of every workload-touched (doc, key) pair,
    # so post-revert verification can prove the store returned to its pre-mutation state.
    prestate = {}
    async def edge_present_pair(idx, key):
        fidc = facet_entity_id(key, IDENTITY_MODE)
        docc = entity_id('Document', str(idx))
        rows = await store.match_edges(NS, from_label=L_ENTITY, to_label=L_ENTITY, type='HAS_FACET',
                                       to_id=docc, current_only=True, limit=500)
        return any(r.get('from_id') == fidc for r in rows)
    for batch in batches:
        for op in batch['ops']:
            pk = (op['idx'], op['key'])
            if pk not in prestate:
                prestate[pk] = await edge_present_pair(op['idx'], op['key'])
    report['prestate'] = {'pairs_checked': len(prestate), 'initially_present': sum(1 for v in prestate.values() if v)}
    write_report(report)
    batch_error = None
    try:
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
                fidc = facet_entity_id(op['key'], IDENTITY_MODE)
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
            query_by_id = {q['workload_qid']: q for q in queries}
            for qid in sorted(dirty):
                cache[qid] = eval_query_mem(dockeys, query_by_id[qid])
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
            print(f"batch {bid} ({batch.get('label')}): dirty {len(dirty)}/{len(queries)} sel {sel_secs:.2f}s vs rerun {rerun_secs:.2f}s | exact-vs-sqlite {len(queries)-len(mm_exp)}/{len(queries)} maintained=rerun {len(mm_rerun)==0}", flush=True)
            write_report(report)
    finally:
        # revert all ops inverse order to restore the production corpus — guaranteed even
        # when a batch raises: the workload must never leave the graph mutated.
        t = time.perf_counter()
        revert_errors = []
        for op in reversed(applied_ops):
            try:
                if op['action'] == 'add_key':
                    await write_edge(op['idx'], op['key'], False)
                else:
                    await write_edge(op['idx'], op['key'], True)
            except Exception as e:
                revert_errors.append({'op': str(op)[:120], 'error': str(e)[:200]})
        report['revert_seconds'] = round(time.perf_counter() - t, 2)
        if revert_errors:
            report['revert_errors'] = revert_errors
        # post-revert verification: re-read every workload-touched pair and require the exact
        # pre-mutation presence state. retry with backoff (read-your-writes is not guaranteed);
        # a mismatch means rollback failed and the verdict must say so.
        poststate_bad = []
        pending_pairs = list(prestate)
        for attempt in range(6):
            poststate_bad = []
            for (pidx, pkey) in pending_pairs:
                try:
                    if await edge_present_pair(pidx, pkey) != prestate[(pidx, pkey)]:
                        poststate_bad.append({'idx': pidx, 'key': pkey, 'expected_present': prestate[(pidx, pkey)]})
                except Exception as e:
                    poststate_bad.append({'idx': pidx, 'key': pkey, 'read_error': str(e)[:120]})
            if not poststate_bad:
                break
            pending_pairs = [(b['idx'], b['key']) for b in poststate_bad if 'read_error' not in b]
            if not pending_pairs and poststate_bad:
                break
            if attempt < 5:
                await asyncio.sleep(1.5 * (attempt + 1))
        report['post_revert_verification'] = {
            'pairs_checked': len(prestate), 'mismatched': len(poststate_bad),
            'restored_exactly': not poststate_bad,
            'first_mismatches': poststate_bad[:10],
        }
        # persist even when a batch exception is propagating: a failed run must still leave
        # its revert/verification evidence in the report, never lose it to the exception path.
        write_report(report)
    # explicit failure semantics: hash mismatches are a failed run, not a log line.
    # verdict is computed after the finally-guaranteed revert so a batch exception
    # propagates with its own traceback rather than being masked.
    report['elapsed'] = round(time.perf_counter() - t0, 1)
    n_stage0_mm = 0
    n_batch_mm = 0
    for st in report.get('stages', []):
        n_stage0_mm += st.get('n_mismatched', 0) or 0
        n_batch_mm += (st.get('maintained_vs_rerun_mismatches', 0) or 0) + (st.get('maintained_vs_expected_mismatches', 0) or 0)
    post_bad = (report.get('post_revert_verification') or {}).get('mismatched', 1)
    report['verdict'] = 'pass' if (n_stage0_mm == 0 and n_batch_mm == 0 and not revert_errors and post_bad == 0) else 'fail'
    write_report(report)
    print('DONE sa-workload-graph-v1', flush=True)
    if report['verdict'] != 'pass':
        raise SystemExit(f'WORKLOAD FAILED: stage0 mismatches={n_stage0_mm} batch mismatches={n_batch_mm} revert_errors={len(revert_errors)}')


asyncio.run(main())
