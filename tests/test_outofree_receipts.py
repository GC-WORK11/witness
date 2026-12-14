"""Out-of-tree reproducible receipts: high fanout/pagination, pure C ABI, skipped-query comparison.

Runs against a writable bolt scratch store with the INSTALLED wheel only — no source tree imports.
Usage: WITNESS_BOLT=bolt://127.0.0.1:24217 WITNESS_TOKEN_FILE=<token> python test_outofree_receipts.py <output.json>
Exits nonzero if any receipt fails.
"""
import json
import os
import sys

import asyncio
import ctypes

out_path = sys.argv[1] if len(sys.argv) > 1 else '/tmp/outoftree-receipts.json'
receipts = {'test': 'out-of-tree reproducible receipts', 'checks': {}}

bolt = os.environ.get('WITNESS_BOLT', 'bolt://127.0.0.1:24217')
token_file = os.environ.get('WITNESS_TOKEN_FILE', '/tmp/hydra-r18/fc/auth-token')
ns = os.environ.get('RECEIPTS_NS', 'outoftree-receipts-ns')


def check(name, ok, detail):
    receipts['checks'][name] = {'pass': bool(ok), 'detail': detail}
    print(('PASS' if ok else 'FAIL'), name, str(detail)[:120])


# ---- 1. pure C ABI: load the shared library directly, no python binding ----
try:
    import witness as _w
    lib_path = os.path.join(os.path.dirname(_w.__file__), 'libwitness_native.so')
    lib = ctypes.CDLL(lib_path)
    ver = None
    for sym in ('wn_abi_version', 'witness_abi_version', 'wn_abi'):
        try:
            fn = getattr(lib, sym)
            fn.restype = ctypes.c_uint32
            ver = fn()
            abi_sym = sym
            break
        except AttributeError:
            continue
    if ver is None:
        check('pure_c_abi', False, 'no abi version symbol found in libwitness_native.so')
    else:
        check('pure_c_abi', ver == 1, f'symbol {abi_sym}() = {ver} (expected 1), loaded direct via ctypes from {lib_path}')
except Exception as ex:
    check('pure_c_abi', False, f'{type(ex).__name__}: {str(ex)[:100]}')


async def graph_checks():
    from selfgraph import SelfGraph
    from selfgraph.stores.hydradb import HydraDBStore
    from witness.adapters.films.credits import FilmCreditExtractor
    token = open(token_file).read().strip()
    store = HydraDBStore(bolt, auth=('neo4j', token))
    g = SelfGraph(store=store, extractor=FilmCreditExtractor(), namespace=ns)

    # ---- 2. high fanout + pagination: one director, 80 films, beyond any display slice ----
    fan = int(os.environ.get("FANOUT_ROWS", "1100"))
    for i in range(fan):
        title = f'Fanout Receipt Film {i:02d}'
        text = f'{title} is a film directed by Fanout Director. {title} stars Fanout Star.'
        await g.insert.text(text, source_id=f'outoftree-fanout-{i:02d}',
                            metadata={'extractor_source_id': f'outoftree-fanout-{i:02d}', 'title': title})
    rows = await store.query_graph(ns, """
        MATCH (a)-[r]->(b) WHERE r.type = 'DIRECTED' RETURN count(r) AS n
    """) if hasattr(store, 'query_graph') else None
    # query through the SDK match layer: collect all edges of the fanout director
    from witness.maintenance import match_all_edges
    from selfgraph._serde import L_ENTITY
    edges = await match_all_edges(store, ns, from_label=L_ENTITY, to_label=L_ENTITY)
    # independent small-page scan: the same corpus read at page_size=997 must yield the identical id set —
    # this exercises real multi-page store pagination (1100 rows crosses even the 1000 default).
    edges_small = await match_all_edges(store, ns, from_label=L_ENTITY, to_label=L_ENTITY, page_size=997)
    check('pagination_independent_page_sizes', {e['props']['id'] for e in edges} == {e['props']['id'] for e in edges_small} and len(edges_small) >= len(edges),
          f'default-page scan {len(edges)} rows vs page_size=997 scan {len(edges_small)} rows — identical id sets')
    # scoped to the single fanout seed: exactly the director's outgoing DIRECTED edges,
    # never a namespace-wide count that could pass on unrelated residue.
    seed_edges = [e for e in edges if e['type'] == 'DIRECTED'
                  and (e.get('from_id') or e['props'].get('from_id')) == 'person:fanout-director']
    dir_edges = seed_edges
    check('high_fanout_ingest', len(dir_edges) == fan,
          f'{len(dir_edges)} seed-scoped DIRECTED edges visible after ingesting {fan} fanout rows (exact match required)')
    # pagination: page through in slices of 25 and confirm union is complete and disjoint
    page = 25
    seen = set()
    total_pages = 0
    ordered = sorted(dir_edges, key=lambda e: e['props']['id'])
    disjoint = True
    for off in range(0, len(ordered), page):
        slice_ids = [e['props']['id'] for e in ordered[off:off + page]]
        if any(s in seen for s in slice_ids):
            disjoint = False
        seen.update(slice_ids)
        total_pages += 1
    check('pagination_beyond_slice', len(seen) == len(dir_edges) and disjoint and total_pages > 1,
          f'{len(seen)}/{len(dir_edges)} unique across {total_pages} display slices of {page}, disjoint={disjoint} '
          '(client-side slice oracle — the BACKEND pagination receipt is pagination_independent_page_sizes: '
          'default-page scan crossing the 1000-row store default vs explicit page_size=997, both full-corpus)')

    # ---- 3. skipped-query comparison: selective maintenance equals rerun-all ----
    from witness.maintenance import maintenance_impact, execute_collection, compare_results, touched_assertions, Overlay, empty_overlay
    # a collection over the fanout graph plus an UNRELATED collection the overlay cannot touch —
    # the oracle must validate selective equivalence with the untouched one skipped.
    colls = [
        {'collection_id': 'fanout-collect', 'constraints': [
            {'predicate': 'DIRECTED', 'seed_id': 'person:fanout-director', 'operator': 'and', 'group': 'main', 'clause_id': 'c1'}]},
        {'collection_id': 'unrelated-collect', 'constraints': [
            {'predicate': 'APPEARED_IN', 'seed_id': 'person:fanout-star', 'operator': 'and', 'group': 'main', 'clause_id': 'c1'}]},
    ]
    try:
        overlay = Overlay(overlay_id='outoftree-probe')
        # victim = the actual final row of backend scan order (the order match_all_edges paginated
        # it off the store, NOT a client-side re-sort) — off-by-one in scan termination shows exactly here.
        scan_ordered = [e for e in edges if e['type'] == 'DIRECTED'
                        and (e.get('from_id') or e['props'].get('from_id')) == 'person:fanout-director']
        victim = scan_ordered[-1]
        victim_id = victim['props']['id']
        victim_film = victim.get('to_id') or victim['props'].get('to_id')
        # explicit baseline counts BEFORE the overlay: both collections executed fully.
        from witness.maintenance import fingerprint_result
        unrelated_base = await execute_collection(store, ns, colls[1], empty_overlay())
        fanout_base = await execute_collection(store, ns, colls[0], empty_overlay())
        n_unrelated_base = len(unrelated_base.get('matches') or [])
        n_fanout_base = len(fanout_base.get('matches') or [])
        fp_unrelated_base = fingerprint_result(unrelated_base)
        overlay.withdrawn_assertions.add(victim_id)
        res = await maintenance_impact(store, ns, colls, overlay)
        aff = res.get('affected') or []
        lost_ids = [x.get('entity_id') for a in aff for x in (a.get('difference') or {}).get('lost', [])]
        # singleton loss: exactly one entity lost across the fanout collection, and it IS the victim
        exact_loss = lost_ids == [victim_film]
        unrelated_skipped = 'unrelated-collect' in (res.get('skipped_collections') or [])
        fanout_affected = any(a.get('collection_id') == 'fanout-collect' for a in aff)
        # post counts + proof equality for the skipped collection: re-executing it WITH the
        # withdrawal overlay applied must yield byte-identical support tuples (assertion id,
        # evidence id, source id+version, quote, offsets) AND nonempty support per match —
        # the withdrawal must not have touched it at all. without the overlay this would
        # compare pristine vs pristine and prove nothing.
        unrelated_post = await execute_collection(store, ns, colls[1], overlay)
        n_unrelated_post = len(unrelated_post.get('matches') or [])
        fp_unrelated_post = fingerprint_result(unrelated_post)
        proof_equal = fp_unrelated_base == fp_unrelated_post
        def _nonempty_support(result):
            # support lives in the proof tree: proof_paths[].steps[].support rows carrying
            # evidence_id + source_version + verbatim quote/offsets. there is no flat
            # match['support'] key in this schema — reading one would vacuously fail.
            for m in (result.get('matches') or []):
                sups = [ev for p in (m.get('proof_paths') or []) for s in (p.get('steps') or []) for ev in (s.get('support') or [])]
                if not sups:
                    return False
                for ev in sups:
                    if isinstance(ev, (list, tuple)):
                        if not (ev[0] and len(ev) > 3 and ev[3]):
                            return False
                    elif not (ev.get('evidence_id') and ev.get('source_version')):
                        return False
            return True
        support_nonempty = _nonempty_support(unrelated_base) and _nonempty_support(unrelated_post)
        ok = (res.get('rerun_all_equivalent') is True and exact_loss and unrelated_skipped and fanout_affected
              and n_unrelated_base == fan and n_unrelated_post == fan and proof_equal and support_nonempty
              and n_fanout_base == fan)
        check('skipped_query_comparison', ok,
              f"oracle validation {res.get('oracle_validation')}: rerun_all_equivalent={res.get('rerun_all_equivalent')}, "
              f"singleton_loss={exact_loss} (lost={lost_ids[:3]} victim={victim_film} scan-order-final-backend-row), "
              f"fanout baseline={n_fanout_base}/{fan}, unrelated baseline/post={n_unrelated_base}/{n_unrelated_post} "
              f"proof_equal={proof_equal} (overlay-applied post vs pristine baseline), support_nonempty={support_nonempty}, fanout_affected={fanout_affected}, "
              f"unrelated_nonempty_skip={unrelated_skipped}, mismatches={res.get('rerun_all_mismatches')}")
    except Exception as ex:
        check('skipped_query_comparison', False, f'{type(ex).__name__}: {str(ex)[:100]}')


try:
    asyncio.run(graph_checks())
except Exception as ex:
    for name in ('high_fanout_ingest', 'pagination_beyond_slice', 'skipped_query_comparison'):
        if name not in receipts['checks']:
            check(name, False, f'{type(ex).__name__}: {str(ex)[:100]}')

npass = sum(1 for c in receipts['checks'].values() if c['pass'])
receipts['summary'] = f"{npass}/{len(receipts['checks'])} checks pass"
with open(out_path, 'w') as f:
    json.dump(receipts, f, indent=2)
print('summary:', receipts['summary'], '->', out_path)
if npass != len(receipts['checks']):
    sys.exit(1)
