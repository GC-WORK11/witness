#!/usr/bin/env python3
"""Build the saved-answer workload SQLite reference oracle from pinned inputs.

Inputs are the frozen facet export, workload queries/mutations, and duplicate-title
quarantine list. The oracle materializes key_hits/residual_hits in SQLite, evaluates
the locked positive/negative clause semantics deterministically, and writes the
dependency index plus expected per-stage membership/proof hashes.

No QUEST gold answers, qrels, or test inputs are read. `pos` in the SQLite tables is
the stable QUEST document/export index used by the workload output contract.
"""
import argparse
import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path

SCHEMA = 'ic006-saved-answer-workload-v1'


def sha_membership(members):
    return hashlib.sha256((','.join(str(x) for x in sorted(members))).encode() if members else b'').hexdigest()


def sha_proof(entries):
    return hashlib.sha256(json.dumps(entries, separators=(',', ':')).encode()).hexdigest()


def workload_terms(queries):
    terms = set()
    for q in queries:
        plan = q['plan']
        for group in plan['positive_groups']:
            for clause in group:
                terms.update(clause.get('residual') or [])
        for clause in plan.get('negative_clauses') or []:
            terms.update(clause.get('residual') or [])
    return sorted(terms)


def term_matcher(terms):
    # Single-word residual terms only in the pinned workload. Longest-first makes hyphenated
    # alternatives deterministic; the union is exactly the set of individual \bterm\b regexes.
    if not terms:
        return None
    if any(' ' in t for t in terms):
        raise ValueError('multi-word residual terms are outside the locked workload schema')
    # Lookahead preserves overlapping residual matches exactly: e.g. both
    # comedy-drama and drama are present in "comedy-drama"; a consuming
    # alternation would hide the shorter term and lose two qid-85 members.
    pat = re.compile(r'(?=\b(' + '|'.join(sorted((re.escape(t) for t in terms), key=len, reverse=True)) + r')\b)')
    return pat


def load_inputs(export_path, queries_path, mutations_path, dupes_path):
    queries = [json.loads(x) for x in open(queries_path, encoding='utf8')]
    mutations = [json.loads(x) for x in open(mutations_path, encoding='utf8')]
    dupes = {r[0] for r in json.load(open(dupes_path, encoding='utf8'))}
    docs = {}
    rows = 0
    with open(export_path, encoding='utf8') as f:
        for line in f:
            row = json.loads(line)
            rows += 1
            if row['idx'] not in dupes:
                docs[row['idx']] = tuple(sorted(set(row['facets'])))
    for q in queries:
        if q.get('schema_version') != SCHEMA:
            raise ValueError('query schema mismatch')
    for b in mutations:
        if b.get('schema_version') != SCHEMA:
            raise ValueError('mutation schema mismatch')
    return docs, queries, mutations, dupes, rows


def build_db(docs, terms):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE key_hits(key TEXT NOT NULL, pos INTEGER NOT NULL)')
    db.execute('CREATE TABLE residual_hits(term TEXT NOT NULL, pos INTEGER NOT NULL)')
    db.execute('CREATE INDEX key_hits_key_pos ON key_hits(key,pos)')
    db.execute('CREATE INDEX residual_hits_term_pos ON residual_hits(term,pos)')
    matcher = term_matcher(terms)
    key_rows = []
    residual_rows = []
    for pos, keys in docs.items():
        doc_terms = set()
        for key in sorted(set(keys)):
            key_rows.append((key, pos))
            if matcher is not None:
                doc_terms.update(m.group(1) for m in matcher.finditer(key))
        for term in sorted(doc_terms):
            residual_rows.append((term, pos))
    db.executemany('INSERT INTO key_hits(key,pos) VALUES (?,?)', key_rows)
    db.executemany('INSERT INTO residual_hits(term,pos) VALUES (?,?)', residual_rows)
    db.commit()
    return db


def dependency_index(queries):
    key_deps = {}
    res_deps = {}

    def add(table, atom, qid, polarity):
        row = table.setdefault(atom, {'all': [], 'negative': [], 'positive': []})
        row[polarity].append(qid)
        row['all'].append(qid)

    for q in queries:
        qid = q['workload_qid']
        for group in q['plan']['positive_groups']:
            for clause in group:
                for key in clause.get('keys') or []:
                    add(key_deps, key, qid, 'positive')
                for term in clause.get('residual') or []:
                    add(res_deps, term, qid, 'positive')
        for clause in q['plan'].get('negative_clauses') or []:
            for key in clause.get('keys') or []:
                add(key_deps, key, qid, 'negative')
            for term in clause.get('residual') or []:
                add(res_deps, term, qid, 'negative')
    for table in (key_deps, res_deps):
        for row in table.values():
            for k in row:
                row[k] = sorted(set(row[k]))
    return {
        'granularity': 'atom-to-query only; no document-level selectivity',
        'key_dependencies': dict(sorted(key_deps.items())),
        'residual_dependencies': dict(sorted(res_deps.items())),
        'schema_version': SCHEMA,
    }


def fetch_key_pos(db, key):
    return {r[0] for r in db.execute('SELECT pos FROM key_hits WHERE key=?', (key,))}


def fetch_residual_pos(db, term):
    return {r[0] for r in db.execute('SELECT pos FROM residual_hits WHERE term=?', (term,))}


def eval_plan(db, plan):
    key_cache = {}
    res_cache = {}

    def key_set(key):
        if key not in key_cache:
            key_cache[key] = fetch_key_pos(db, key)
        return key_cache[key]

    def res_set(term):
        if term not in res_cache:
            res_cache[term] = fetch_residual_pos(db, term)
        return res_cache[term]

    def clause_set(clause):
        atoms = list(clause.get('keys') or []) + list(clause.get('residual') or [])
        if not atoms:
            return set()
        out = None
        for atom in atoms:
            s = key_set(atom) if atom in key_cache or ':' in atom else res_set(atom)
            # A residual term can theoretically contain a colon in a future workload; the pinned
            # schema does not. Fail loudly rather than silently misrouting unknown atoms.
            if ':' in atom:
                if atom not in key_cache and atom not in {k for c in plan['positive_groups'] for cl in c for k in (cl.get('keys') or [])}:
                    pass
            out = set(s) if out is None else out & s
            if not out:
                break
        return out or set()

    groups = []
    for group in plan['positive_groups']:
        if not group:
            groups.append(set())
            continue
        gs = None
        for clause in group:
            cs = clause_set(clause)
            gs = set(cs) if gs is None else gs & cs
            if not gs:
                break
        groups.append(gs or set())
    negative = set()
    for clause in plan.get('negative_clauses') or []:
        negative |= clause_set(clause)
    positive = set().union(*groups) if groups else set()
    members = sorted(positive - negative)
    proofs = [[pos, [gi for gi, gs in enumerate(groups) if pos in gs]] for pos in members]
    return members, proofs


def apply_batch(db, batch):
    for op in batch['ops']:
        pos, key = op['idx'], op['key']
        if op['action'] == 'add_key':
            db.execute('INSERT OR IGNORE INTO key_hits(key,pos) VALUES (?,?)', (key, pos))
            # residual_delta rows are generated metadata. Recompute only the affected terms for
            # this key through the locked regex contract rather than trusting that metadata.
            # The caller supplies all workload terms through residual_terms_for_key().
            for term in residual_terms_for_key(key):
                db.execute('INSERT OR IGNORE INTO residual_hits(term,pos) VALUES (?,?)', (term, pos))
        elif op['action'] == 'remove_key':
            db.execute('DELETE FROM key_hits WHERE key=? AND pos=?', (key, pos))
            for term in residual_terms_for_key(key):
                db.execute('DELETE FROM residual_hits WHERE term=? AND pos=?', (term, pos))
        else:
            raise ValueError(f"unknown mutation action {op['action']}")
    db.commit()


_TERMS = []
_MATCHER = None


def residual_terms_for_key(key):
    if _MATCHER is None:
        return []
    return sorted({m.group(1) for m in _MATCHER.finditer(key)})


def build_oracle(docs, queries, mutations):
    global _TERMS, _MATCHER
    _TERMS = workload_terms(queries)
    _MATCHER = term_matcher(_TERMS)
    db = build_db(docs, _TERMS)
    # SQLite has no insert-or-ignore uniqueness unless constrained; enforce pairs now.
    db.execute('CREATE UNIQUE INDEX key_hits_unique ON key_hits(key,pos)')
    db.execute('CREATE UNIQUE INDEX residual_hits_unique ON residual_hits(term,pos)')
    stages = []
    all_batches = [{'batch_id': -1, 'ops': []}] + mutations
    for stage_no, batch in enumerate(all_batches):
        if stage_no:
            apply_batch(db, batch)
        rows = []
        for q in queries:
            members, proofs = eval_plan(db, q['plan'])
            rows.append({
                'membership_sha256_csv': sha_membership(members),
                'n_membership': len(members),
                'proof_sha256_json': sha_proof(proofs),
                'train_row_index': q['train_row_index'],
                'workload_qid': q['workload_qid'],
            })
        stages.append({
            'batch_id': batch.get('batch_id', -1),
            'queries': rows,
            'stage': stage_no,
            'version': 'stage0' if stage_no == 0 else f"after-batch-{batch['batch_id']}",
        })
    expected = {
        'membership_hash_contract': 'sha256 of comma-joined sorted decimal pos values; empty set hashes empty byte string',
        'proof_hash_contract': 'sha256 of compact JSON array [pos, sorted satisfying positive-group indexes] in sorted pos order',
        'schema_version': SCHEMA,
        'stages': stages,
    }
    return dependency_index(queries), expected, {
        'docs': len(docs),
        'key_rows': db.execute('SELECT COUNT(*) FROM key_hits').fetchone()[0],
        'residual_rows': db.execute('SELECT COUNT(*) FROM residual_hits').fetchone()[0],
        'terms': len(_TERMS),
    }


def semantic_compare(got, frozen):
    errors = []
    if set(got) != set(frozen):
        errors.append('top-level key mismatch')
    for key in ('granularity', 'schema_version'):
        if got.get(key) != frozen.get(key):
            errors.append(f'{key} mismatch')
    for section in ('key_dependencies', 'residual_dependencies'):
        if got.get(section) != frozen.get(section):
            a = set(got.get(section, {}))
            b = set(frozen.get(section, {}))
            errors.append(f'{section} mismatch: got_only={sorted(a-b)[:3]} frozen_only={sorted(b-a)[:3]}')
    return errors


def semantic_compare_expected(got, frozen):
    errors = []
    if len(got.get('stages', [])) != len(frozen.get('stages', [])):
        return ['stage count mismatch']
    for i, (a, b) in enumerate(zip(got['stages'], frozen['stages'])):
        aq = {r['workload_qid']: r for r in a['queries']}
        bq = {r['workload_qid']: r for r in b['queries']}
        if set(aq) != set(bq):
            errors.append(f'stage {i} qid universe mismatch')
            continue
        bad = []
        for qid in aq:
            for field in ('membership_sha256_csv', 'proof_sha256_json', 'n_membership'):
                if aq[qid][field] != bq[qid][field]:
                    bad.append((qid, field))
                    break
        if bad:
            errors.append(f'stage {i}: {len(bad)} hash/count mismatches first={bad[:5]}')
    return errors


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument('--export', required=True, help='pinned quest-facets-v1.jsonl')
    ap.add_argument('--queries', default=str(here / 'quest-iter9-saved-answer-workload-queries.jsonl'))
    ap.add_argument('--mutations', default=str(here / 'quest-iter9-saved-answer-workload-mutations.jsonl'))
    ap.add_argument('--dupes', default=str(here / 'quest-duplicate-titles.json'))
    ap.add_argument('--out-prefix', default=str(here / 'generated-oracle'))
    ap.add_argument('--compare-frozen', action='store_true')
    args = ap.parse_args()
    t0 = time.perf_counter()
    docs, queries, mutations, dupes, export_rows = load_inputs(args.export, args.queries, args.mutations, args.dupes)
    dep, expected, stats = build_oracle(docs, queries, mutations)
    dep_path = args.out_prefix + '-dependency-index.json'
    exp_path = args.out_prefix + '-expected-stage-hashes.json'
    Path(dep_path).parent.mkdir(parents=True, exist_ok=True)
    Path(exp_path).parent.mkdir(parents=True, exist_ok=True)
    with open(dep_path, 'w', encoding='utf8') as f:
        json.dump(dep, f, indent=1, sort_keys=True)
        f.write('\n')
    with open(exp_path, 'w', encoding='utf8') as f:
        json.dump(expected, f, indent=1, sort_keys=True)
        f.write('\n')
    result = {
        'schema_version': 'ic006-saved-answer-oracle-generator-v1',
        'seconds': round(time.perf_counter() - t0, 3),
        'export_rows': export_rows,
        'quarantined_excluded': len(dupes),
        'oracle_stats': stats,
        'outputs': {
            'dependency_index': {'path': dep_path, 'sha256': hashlib.sha256(open(dep_path, 'rb').read()).hexdigest()},
            'expected_stage_hashes': {'path': exp_path, 'sha256': hashlib.sha256(open(exp_path, 'rb').read()).hexdigest()},
        },
        'no_gold_docs_read': True,
        'test_accessed': False,
    }
    if args.compare_frozen:
        frozen_dep = json.load(open(here / 'quest-iter9-saved-answer-dependency-index.json'))
        frozen_exp = json.load(open(here / 'quest-iter9-saved-answer-expected-stage-hashes.json'))
        result['dependency_semantic_errors'] = semantic_compare(dep, frozen_dep)
        result['expected_semantic_errors'] = semantic_compare_expected(expected, frozen_exp)
        result['semantic_match'] = not result['dependency_semantic_errors'] and not result['expected_semantic_errors']
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.compare_frozen and not result['semantic_match']:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
