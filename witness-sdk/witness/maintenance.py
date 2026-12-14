from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from selfgraph._serde import L_ENTITY, L_EVIDENCE, L_SOURCE_VERSION

import os

NATIVE_STATS = {'native_intersections': 0, 'native_differences': 0, 'native_active': False}


def _native_lib():
    """Three explicit modes, never a silent substitution:
    WITNESS_NATIVE=1 (default): require native — raise NativeUnavailable if absent/corrupt/ABI-mismatched.
    WITNESS_NATIVE=0: pure Python, no native loading attempted.
    WITNESS_NATIVE=auto: prefer native; fall back with a loud recorded warning."""
    mode = os.environ.get('WITNESS_NATIVE', '1')
    if mode == '0':
        return None
    try:
        from witness.native import load_engine, NativeUnavailable
        lib = load_engine()
        NATIVE_STATS['native_active'] = True
        return lib
    except Exception as e:
        if mode == 'auto':
            NATIVE_STATS['native_fallbacks'] = NATIVE_STATS.get('native_fallbacks', 0) + 1
            NATIVE_STATS['native_fallback_reason'] = f'{type(e).__name__}: {e}'
            return None
        from witness.native import NativeUnavailable
        raise NativeUnavailable(
            f'native engine required (WITNESS_NATIVE=1) but unavailable: {type(e).__name__}: {e}. '
            'Set WITNESS_NATIVE=0 for explicit pure-Python or auto for warned fallback.') from e


@dataclass(frozen=True)
class Constraint:
    clause_id: str
    seed_id: str
    predicate: str
    operator: str = 'and'
    group: str = 'main'


@dataclass
class Overlay:
    overlay_id: str
    withdrawn_assertions: set[str] = field(default_factory=set)
    withdrawn_evidence: set[str] = field(default_factory=set)
    withdrawn_sources: set[str] = field(default_factory=set)
    added_facts: list[dict[str, Any]] = field(default_factory=list)

    def inverse_summary(self) -> list[str]:
        out = []
        if self.withdrawn_assertions:
            out.append('restore assertions: ' + ', '.join(sorted(self.withdrawn_assertions)))
        if self.withdrawn_evidence:
            out.append('restore evidence: ' + ', '.join(sorted(self.withdrawn_evidence)))
        if self.withdrawn_sources:
            out.append('restore sources: ' + ', '.join(sorted(self.withdrawn_sources)))
        return out


def empty_overlay(overlay_id='empty'):
    return Overlay(overlay_id=overlay_id)


def _public_edge(row: dict[str, Any]) -> dict[str, Any]:
    p = row['props']
    return {
        'assertion_id': p['id'],
        'subject_id': row['from_id'],
        'predicate': row['type'],
        'object_id': row['to_id'],
        'revision': p.get('revision'),
        'status': 'current' if p.get('is_current') else 'retired',
        'invalidated_at': p.get('invalidated_at'),
        'invalidated_by': p.get('invalidated_by'),
    }


def _public_evidence(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'evidence_id': row['id'],
        'source_id': row.get('source_id'),
        'source_version': row.get('source_version'),
        'chunk_id': row.get('chunk_id'),
        'quote': row.get('quote'),
        'start_offset': row.get('start_offset'),
        'end_offset': row.get('end_offset'),
        'provenance': 'catalog',
    }


async def match_all_nodes(store, ns: str, label: str, *, page_size: int = 1000, **kw) -> list[dict]:
    """Paginate match_nodes to completion; explicit failure on scan error, never silent truncation."""
    rows = []
    skip = 0
    while True:
        try:
            page = await store.match_nodes(ns, label, skip=skip, limit=page_size, **kw)
        except Exception as e:
            raise MaintenanceError(f'node scan incomplete at skip {skip}: {type(e).__name__}: {e}') from e
        rows.extend(page)
        if len(page) < page_size:
            return rows
        skip += len(page)


async def evidence_for(store, ns: str, assertion_id: str, overlay: Overlay, version_cache: dict[str, dict[str, Any] | None] | None = None) -> list[dict[str, Any]]:
    rows = await match_all_nodes(store, ns, L_EVIDENCE, equals={'target_id': assertion_id}, order_by='id')
    out = []
    if version_cache is None:
        version_cache = {}
    for row in rows:
        ev = _public_evidence(row)
        if ev['evidence_id'] in overlay.withdrawn_evidence:
            continue
        if ev['source_id'] in overlay.withdrawn_sources and not str(ev.get('source_version') or '').startswith('overlay:'):
            continue
        sv = ev['source_version']
        if sv and not str(sv).startswith('manual:'):
            if sv not in version_cache:
                version_cache[sv] = await store.get_node(ns, L_SOURCE_VERSION, sv)
            version = version_cache[sv]
            if version is not None and version.get('replaced_by'):
                continue
        out.append(ev)
    return out


async def batched_evidence(store, ns: str, assertion_ids: list[str], overlay: Overlay) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {a: [] for a in assertion_ids}
    version_cache: dict[str, dict[str, Any] | None] = {}
    for i in range(0, len(assertion_ids), 400):
        chunk = assertion_ids[i:i + 400]
        rows = await match_all_nodes(store, ns, L_EVIDENCE, any_of={'target_id': chunk}, order_by='id')
        for row in rows:
            ev = _public_evidence(row)
            if ev['evidence_id'] in overlay.withdrawn_evidence:
                continue
            if ev['source_id'] in overlay.withdrawn_sources and not str(ev.get('source_version') or '').startswith('overlay:'):
                continue
            sv = ev['source_version']
            if sv and not str(sv).startswith('manual:'):
                if sv not in version_cache:
                    version_cache[sv] = await store.get_node(ns, L_SOURCE_VERSION, sv)
                version = version_cache[sv]
                if version is not None and version.get('replaced_by'):
                    continue
            tid = row.get('target_id')
            if tid in out:
                out[tid].append(ev)
    return out



class MaintenanceError(Exception):
    """Explicit failure for incomplete graph scans; never silently truncate."""


async def match_all_edges(store, ns: str, *, page_size: int = 1000, **kw) -> list[dict]:
    """Paginate match_edges to completion with skip over the stable sid ordering.
    Fails explicitly if a page cannot be read. Pages are read in sequence without a
    cross-page snapshot: a concurrent writer can interleave, so callers that need a
    consistent revision must verify the count/identity against a stable oracle."""
    rows = []
    skip = 0
    while True:
        try:
            page = await store.match_edges(ns, limit=page_size, skip=skip, **kw)
        except Exception as e:
            raise MaintenanceError(f'edge scan incomplete at skip {skip}: {type(e).__name__}: {e}') from e
        rows.extend(page)
        if len(page) < page_size:
            return rows
        skip += len(page)

async def constraint_candidates(store, ns: str, constraint: Constraint, overlay: Overlay) -> dict[str, dict[str, Any]]:
    rows = await match_all_edges(
        store, ns,
        from_label=L_ENTITY,
        to_label=L_ENTITY,
        type=constraint.predicate,
        from_id=constraint.seed_id,
        current_only=True,
    )
    rows = [r for r in rows if r['props']['id'] not in overlay.withdrawn_assertions]
    evmap = await batched_evidence(store, ns, [r['props']['id'] for r in rows], overlay) if rows else {}
    candidates: dict[str, dict[str, Any]] = {}
    for row in rows:
        rid = row['props']['id']
        ev = evmap.get(rid, [])
        if not ev:
            continue
        ent = row['to_id']
        first = ev[0]
        step = {
            **_public_edge(row),
            'source_id': first['source_id'], 'source_version': first['source_version'], 'chunk_id': first['chunk_id'],
            'start_offset': first['start_offset'], 'end_offset': first['end_offset'], 'excerpt': first['quote'],
            'provenance': first['provenance'], 'support': ev,
        }
        candidates.setdefault(ent, {'entity_id': ent, 'proof_steps': []})['proof_steps'].append(step)
    merged_facts: dict[str, dict] = {}
    for fact in overlay.added_facts:
        existing = merged_facts.get(fact.get('id'))
        if existing is None:
            merged_facts[fact.get('id')] = {**fact, 'evidence': list(fact.get('evidence') or [])}
            continue
        seen_ev = {e.get('evidence_id') for e in existing['evidence'] if isinstance(e, dict)}
        for ev in fact.get('evidence') or []:
            if isinstance(ev, dict) and ev.get('evidence_id') not in seen_ev:
                existing['evidence'].append(ev)
                seen_ev.add(ev.get('evidence_id'))
    for fact in merged_facts.values():
        if fact['from_id'] != constraint.seed_id or fact['type'] != constraint.predicate:
            continue
        if fact['id'] in overlay.withdrawn_assertions:
            continue
        evidence = [
            ev for ev in fact.get('evidence') or []
            if isinstance(ev, dict) and ev.get('source_id') and ev.get('quote')
            and ev.get('evidence_id')
            and ev.get('evidence_id') not in overlay.withdrawn_evidence
            and (ev.get('source_id') not in overlay.withdrawn_sources
                 or str(ev.get('source_version') or '').startswith('overlay:'))
        ]
        if not evidence:
            continue
        ent = fact['to_id']
        first = evidence[0]
        step = {
            'assertion_id': fact['id'],
            'subject_id': fact['from_id'],
            'predicate': fact['type'],
            'object_id': fact['to_id'],
            'revision': 1,
            'status': 'current',
            'invalidated_at': None,
            'invalidated_by': None,
            'source_id': first['source_id'], 'source_version': first['source_version'], 'chunk_id': first.get('chunk_id'),
            'start_offset': first.get('start_offset'), 'end_offset': first.get('end_offset'), 'excerpt': first.get('quote'),
            'provenance': first.get('provenance', 'visitor-supplied'),
            'support': evidence,
        }
        candidates.setdefault(ent, {'entity_id': ent, 'proof_steps': []})['proof_steps'].append(step)
    return candidates


async def execute_collection(store, ns: str, collection: dict[str, Any], overlay: Overlay) -> dict[str, Any]:
    started = time.perf_counter()
    constraints = [Constraint(**c) for c in collection['constraints']]
    groups = sorted({c.group for c in constraints if c.operator == 'and'})
    union: dict[str, dict[str, Any]] = {}
    group_debug = {}
    for group in groups or ['main']:
        positives = [c for c in constraints if c.operator == 'and' and c.group == group]
        if not positives:
            continue
        current = await constraint_candidates(store, ns, positives[0], overlay)
        clause_counts = {positives[0].clause_id: len(current)}
        proofs = {eid: {'proof_steps': list(v['proof_steps']), 'clauses': [positives[0].clause_id]} for eid, v in current.items()}
        for constraint in positives[1:]:
            nxt = await constraint_candidates(store, ns, constraint, overlay)
            clause_counts[constraint.clause_id] = len(nxt)
            lib = _native_lib()
            if lib is not None:
                from witness.native import Interner, make_posting, native_intersect
                inter = Interner()
                # intern candidates; proofs passed as single placeholder rows (the native
                # algebra selects survivors; proof payload merge happens below in Python)
                cur_ids = sorted(proofs, key=inter.intern)
                nxt_ids = sorted(nxt, key=inter.intern)
                pla, _ka = make_posting([inter.intern(x) for x in cur_ids],
                                        [[(0, 0)] for _ in cur_ids])
                plb, _kb = make_posting([inter.intern(x) for x in nxt_ids],
                                        [[(0, 0)] for _ in nxt_ids])
                surv, _merged = native_intersect(lib, pla, plb)
                NATIVE_STATS['native_intersections'] += 1
                survivor_ids = {inter.lookup(x) for x in surv}
                new_proofs = {}
                for eid in survivor_ids:
                    row = proofs[eid]
                    row['proof_steps'].extend(nxt[eid]['proof_steps'])
                    row['clauses'].append(constraint.clause_id)
                    new_proofs[eid] = row
                proofs = new_proofs
            else:
                for eid in list(proofs):
                    if eid not in nxt:
                        del proofs[eid]
                        continue
                    proofs[eid]['proof_steps'].extend(nxt[eid]['proof_steps'])
                    proofs[eid]['clauses'].append(constraint.clause_id)
        group_debug[group] = {'positive_count': len(positives), 'candidate_count': len(proofs), 'clause_candidate_counts': clause_counts}
        for eid, row in proofs.items():
            union.setdefault(eid, {'entity_id': eid, 'proof_steps': [], 'clauses': []})
            seen = {(s['assertion_id'], tuple(x['evidence_id'] for x in s['support'])) for s in union[eid]['proof_steps']}
            for step in row['proof_steps']:
                key = (step['assertion_id'], tuple(x['evidence_id'] for x in step['support']))
                if key not in seen:
                    union[eid]['proof_steps'].append(step)
            union[eid]['clauses'] = sorted(set(union[eid]['clauses']) | set(row['clauses']))

    negative_hits = {}
    negatives = [c for c in constraints if c.operator == 'not']
    neg_cache = {}
    for constraint in negatives:
        neg_cache[(constraint.clause_id, constraint.seed_id, constraint.predicate)] = await constraint_candidates(store, ns, constraint, overlay)
    for eid in list(union):
        for constraint in negatives:
            hits = neg_cache[(constraint.clause_id, constraint.seed_id, constraint.predicate)]
            if eid in hits:
                negative_hits.setdefault(eid, []).extend(hits[eid]['proof_steps'])
                del union[eid]
                break

    matches = []
    dependencies = set()
    for steps in negative_hits.values():
        for step in steps:
            dependencies.add('rid:' + step['assertion_id'])
            for ev in step['support']:
                dependencies.add('ev:' + ev['evidence_id'])
                dependencies.add('src:' + str(ev['source_id']))
    for eid, row in sorted(union.items()):
        ent = await store.get_node(ns, L_ENTITY, eid)
        steps = row['proof_steps']
        for step in steps:
            dependencies.add('rid:' + step['assertion_id'])
            for ev in step['support']:
                dependencies.add('ev:' + ev['evidence_id'])
                dependencies.add('src:' + str(ev['source_id']))
        matches.append({
            'entity_id': eid,
            'display': None if ent is None else ent.get('name'),
            'status': 'matched',
            'clauses': row['clauses'],
            'display_meta': {'title': None if ent is None else ent.get('name'), 'roles': sorted({s['predicate'] for s in steps})},
            'proof_paths': [{'steps': steps}],
            'unresolved': [],
            'conflicts': [],
            'coverage': {'complete': True},
            'reasons': ['all positive clauses have current cited support'],
        })
    for c in constraints:
        dependencies.add('mon:' + c.seed_id + ':' + c.predicate)
    return {
        'collection_id': collection['collection_id'],
        'status': 'ok' if matches else 'empty',
        'matches': matches,
        'negative_hits': negative_hits,
        'dependencies': sorted(dependencies),
        'group_debug': group_debug,
        'timing_ms': round((time.perf_counter() - started) * 1000, 3),
    }


def fingerprint_result(result: dict[str, Any]) -> dict[str, Any]:
    rows = {}
    for m in result['matches']:
        proof = []
        for path in m['proof_paths']:
            for s in path['steps']:
                # version/offset/quote are part of the proof identity: a stable evidence id with
                # a changed source version is a CHANGED proof, and undo-exactness must compare it.
                proof.append((s['assertion_id'], tuple(
                    (x['evidence_id'], x.get('source_id'), x.get('chunk_id'), x.get('source_version'),
                     x.get('quote'), x.get('start_offset'), x.get('end_offset'))
                    for x in s['support'])))
        rows[m['entity_id']] = tuple(sorted(proof))
    return rows


def _native_entity_delta(a_keys, b_keys):
    """Entity-level added/lost via the native engine; None when native unavailable or disabled."""
    lib = _native_lib()
    if lib is None:
        return None
    import ctypes
    from ctypes import c_int64, c_size_t
    from witness.native import Interner
    inter = Interner()
    ai = sorted(inter.intern(x) for x in a_keys)
    bi = sorted(inter.intern(x) for x in b_keys)
    def _arr64(values):
        arr = (c_int64 * max(len(values), 1))()
        for i, v in enumerate(values):
            arr[i] = v
        return arr
    aarr, barr = _arr64(ai), _arr64(bi)
    cap = max(len(ai), len(bi), 1)
    added_buf, lost_buf = _arr64([0] * cap), _arr64([0] * cap)
    n_added, n_lost = c_size_t(0), c_size_t(0)
    rc = lib.wn_support_delta(aarr, len(ai), barr, len(bi),
                              added_buf, ctypes.byref(n_added), cap,
                              lost_buf, ctypes.byref(n_lost), cap)
    if rc != 0:
        return None
    NATIVE_STATS['native_differences'] = NATIVE_STATS.get('native_differences', 0) + 1
    added = sorted(inter.lookup(added_buf[i]) for i in range(n_added.value))
    lost = sorted(inter.lookup(lost_buf[i]) for i in range(n_lost.value))
    return added, lost



def _lost_row(eid: str, after: dict[str, Any], entity_decisive: dict) -> dict[str, Any]:
    """Classify a lost match honestly: excluded when the after-state records the entity
    in a negative clause's hits, positive-support loss otherwise. The negative-hit
    classification is structural (the entity matched a 'not' clause's candidates);
    it does not by itself prove causation — decisive_assertions carries that evidence."""
    neg = after.get('negative_hits') or {}
    if eid in neg:
        # the blocker relations in negative_hits ARE the causal exclusion evidence — positive
        # steps of the entity are not. include the actual blocker assertion ids so consumers
        # (and undo/re-enable flows) see exactly which assertion rules this entity out.
        blockers = sorted({hit.get('assertion_id') for hit in (neg.get(eid) or []) if isinstance(hit, dict) and hit.get('assertion_id')})
        merged = sorted(set(entity_decisive[eid]) | set(blockers))
        return {'entity_id': eid, 'kind': 'excluded', 'decisive_assertions': merged,
                'blocker_assertions': blockers,
                'reason': 'matches a negative exclusion clause in the after state'}
    return {'entity_id': eid, 'kind': 'lost_support', 'decisive_assertions': entity_decisive[eid],
            'reason': 'no qualifying positive path with current cited support in the after state'}


def compare_results(before: dict[str, Any], after: dict[str, Any], decisive: set[str] | None = None) -> dict[str, Any]:
    a = fingerprint_result(before)
    b = fingerprint_result(after)
    native = _native_entity_delta(list(a), list(b))
    if native is not None:
        added, lost = native
    else:
        added = sorted(set(b) - set(a))
        lost = sorted(set(a) - set(b))
    retained = sorted(set(a) & set(b))
    proof_changed = sorted(eid for eid in retained if a[eid] != b[eid])
    stable = sorted(eid for eid in retained if a[eid] == b[eid])
    if decisive is None:
        decisive = {rid for eid in added + lost + proof_changed for step in b.get(eid, a.get(eid, ())) for rid in [step[0]]}
    entity_decisive = {}
    for eid in set(a) | set(b):
        observed = {step[0] for step in a.get(eid, ())} | {step[0] for step in b.get(eid, ())}
        # never attach unrelated decisive assertions: no overlap means this entity's change
        # is not explained by the overlay's touch set — empty is honest, everything is noise.
        entity_decisive[eid] = sorted(decisive & observed)
    # newly-enabled rows: the causal evidence for re-enablement is the blocker that WAS
    # excluding them — which lives in the BEFORE side's negative_hits. include those prior
    # blocker assertions (the re-enable proof) so undo/reverse-direction diffs are as
    # evidence-complete as forward exclusion diffs.
    before_neg = before.get('negative_hits') or {}

    def added_row(x):
        prior_blockers = sorted({hit.get('assertion_id') for hit in (before_neg.get(x) or []) if isinstance(hit, dict) and hit.get('assertion_id')})
        merged = sorted(set(entity_decisive[x]) | set(prior_blockers))
        row = {'entity_id': x, 'kind': 'newly_enabled', 'decisive_assertions': merged}
        if prior_blockers:
            row['re_enabled_by_withdrawal_of'] = prior_blockers
        return row

    # causal assertions surfaced at row level, for global synchronization
    _row_causal = set()
    after_neg = after.get('negative_hits') or {}
    for x in lost:
        _row_causal.update(hit.get('assertion_id') for hit in (after_neg.get(x) or []) if isinstance(hit, dict) and hit.get('assertion_id'))
    for x in added:
        _row_causal.update(hit.get('assertion_id') for hit in (before_neg.get(x) or []) if isinstance(hit, dict) and hit.get('assertion_id'))

    return {
        'added': [added_row(x) for x in added],
        'lost': [_lost_row(x, after, entity_decisive) for x in lost],
        'retained': [{'entity_id': x, 'proof_status': 'changed' if x in proof_changed else 'unchanged', 'decisive_assertions': entity_decisive[x]} for x in retained],
        'proof_changed': proof_changed,
        'stable': stable,
        # global decisive is the union of the overlay touch set AND every row-level causal
        # assertion (exclusion blockers on lost rows, withdrawn blockers on re-enabled rows) —
        # a row must never carry causal evidence the global list omits.
        'decisive_assertions': sorted(decisive | _row_causal),
        'complete': True,
    }


def touched_assertions(before: dict[str, Any], after: dict[str, Any], overlay: Overlay) -> set[str]:
    out = set(overlay.withdrawn_assertions)
    # scratch-harvested facts are corpus, not edits: they ride in BOTH baseline and changed
    # overlays, so treating them as touched marks every dependent decisive on any withdrawal —
    # the exact false-positive reproduced withdrawing an unrelated scratch assertion.
    out.update(f['id'] for f in overlay.added_facts if not f.get('scratch_harvested'))
    for result in (before, after):
        for match in result['matches']:
            for path in match['proof_paths']:
                for step in path['steps']:
                    if step['assertion_id'] in overlay.withdrawn_assertions:
                        out.add(step['assertion_id'])
                    for ev in step['support']:
                        if ev['evidence_id'] in overlay.withdrawn_evidence or (ev['source_id'] in overlay.withdrawn_sources and not str(ev.get('source_version') or '').startswith('overlay:')):
                            out.add(step['assertion_id'])
    return out


def correction_keys(overlay: Overlay) -> set[str]:
    keys = set()
    keys.update('rid:' + x for x in overlay.withdrawn_assertions)
    keys.update('ev:' + x for x in overlay.withdrawn_evidence)
    keys.update('src:' + x for x in overlay.withdrawn_sources)
    # scratch-harvested facts are corpus, not corrections: they ride in BOTH baseline and
    # changed overlays, so they must not generate touch keys (a key here would mark every
    # dependent collection affected on any overlay, destroying the selective-maintenance signal).
    keys.update('rid:' + f['id'] for f in overlay.added_facts if not f.get('scratch_harvested'))
    keys.update('mon:' + f['from_id'] + ':' + f['type'] for f in overlay.added_facts if not f.get('scratch_harvested'))
    return keys


def collection_key(collection: dict[str, Any]) -> str:
    """Stable identity of a saved collection spec for baseline caching."""
    import hashlib, json
    return hashlib.sha256(json.dumps(collection, sort_keys=True, default=str).encode()).hexdigest()[:24]


async def maintenance_impact(store, ns: str, collections: list[dict[str, Any]], overlay: Overlay,
                             baseline_cache: dict[str, dict[str, Any]] | None = None,
                             base_overlay: Overlay | None = None) -> dict[str, Any]:
    # base_overlay: when the effective query corpus includes facts beyond the backing store
    # (e.g. scratch-harvested user ingestions unified at query time), the baseline must be
    # evaluated over those same facts or every comparison validates a smaller corpus than the
    # one queries actually see. The delta stays the asymmetry between base_overlay and overlay.
    eff_base = base_overlay if base_overlay is not None else empty_overlay()
    keys = correction_keys(overlay)
    before_all = []
    cache_hits = 0
    cache_misses = 0
    for c in collections:
        ck = collection_key(c)
        cached = baseline_cache.get(ck) if baseline_cache is not None else None
        if cached is not None:
            before_all.append((c, cached))
            cache_hits += 1
        else:
            before = await execute_collection(store, ns, c, eff_base)
            before_all.append((c, before))
            cache_misses += 1
            if baseline_cache is not None:
                import copy
                baseline_cache[ck] = copy.deepcopy(before)
    affected = []
    skipped = []
    rerun_rows = []
    lib = _native_lib()
    native_marks = None
    if lib is not None and before_all:
        import ctypes
        from ctypes import c_int64, c_size_t, c_uint8
        from witness.native import Interner
        inter = Interner()
        key_ints = sorted(inter.intern(k) for k in keys)
        all_deps: list[int] = []
        deps_index = [0]
        for c, before in before_all:
            dep_ints = sorted({inter.intern(d) for d in before['dependencies']})
            all_deps.extend(dep_ints)
            deps_index.append(len(all_deps))
        def _arr64(values):
            arr = (c_int64 * max(len(values), 1))()
            for i, v in enumerate(values):
                arr[i] = v
            return arr
        darr = _arr64(all_deps)
        iarr = _arr64(deps_index)
        karr = _arr64(key_ints)
        affected_buf = (c_uint8 * len(before_all))()
        rc = lib.wn_select_affected(darr, iarr, len(before_all), karr, len(key_ints), affected_buf)
        if rc == 0:
            NATIVE_STATS['native_differences'] += 0  # selection counted separately below
            NATIVE_STATS['native_selections'] = NATIVE_STATS.get('native_selections', 0) + 1
            native_marks = list(affected_buf)
    for idx, (c, before) in enumerate(before_all):
        deps = set(before['dependencies'])
        is_affected = bool(native_marks[idx]) if native_marks is not None else bool(deps & keys)
        if is_affected:
            after = await execute_collection(store, ns, c, overlay)
            diff = compare_results(before, after, touched_assertions(before, after, overlay))
            stale_missing = len(diff['added'])
            stale_incorrect = len(diff['lost'])
            stale_proof = len(diff['proof_changed'])
            affected.append({
                'collection_id': c['collection_id'],
                'before_status': before['status'],
                'after_status': after['status'],
                'difference': diff,
                'stale_errors_if_not_maintained': {
                    'newly_enabled_missing': stale_missing,
                    'lost_still_shown': stale_incorrect,
                    'retained_with_stale_proof': stale_proof,
                },
                'what_brings_lost_back': overlay.inverse_summary() if diff['lost'] else [],
                'proof_repair_without_loss': bool(diff['proof_changed']) and not diff['lost'],
                'surviving_paths': [m for m in after['matches']],
                'timing_ms': after['timing_ms'],
            })
            rerun_rows.append((c['collection_id'], before, after, diff))
        else:
            skipped.append(c['collection_id'])
    validate = os.environ.get('WITNESS_ORACLE_VALIDATION', '1') != '0'
    rerun_all_mismatches = []
    validation_rows = [] if validate else None
    for c, before in (before_all if validate else []):
        after = await execute_collection(store, ns, c, overlay)
        expected = compare_results(before, after, touched_assertions(before, after, overlay))
        got = next((x[3] for x in rerun_rows if x[0] == c['collection_id']), {'added': [], 'lost': [], 'retained': [], 'proof_changed': [], 'stable': []})
        if c['collection_id'] in skipped:
            # the selective path predicts NO change for this collection; the empty diff is its prediction.
            # a non-empty oracle diff proves the dependency index incomplete — count as mismatch, never fabricate.
            prediction = {'added': [], 'lost': [], 'retained': [], 'proof_changed': [], 'stable': []}
            if expected['added'] or expected['lost'] or expected['proof_changed']:
                rerun_all_mismatches.append(c['collection_id'])
        elif got != expected:
            rerun_all_mismatches.append(c['collection_id'])
    return {
        'overlay_id': overlay.overlay_id,
        'affected': affected,
        'skipped_collections': skipped,
        'work_saved': {'collections_skipped': len(skipped), 'collections_total': len(collections)},
        'rerun_all_equivalent': (not rerun_all_mismatches) if validate else None,
        'oracle_validation': 'enabled' if validate else 'disabled',
        'rerun_all_mismatches': rerun_all_mismatches,
        'baseline_cache': {'hits': cache_hits, 'misses': cache_misses,
                           'active': baseline_cache is not None},
    }
