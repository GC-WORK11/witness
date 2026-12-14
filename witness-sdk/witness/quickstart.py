"""Verbatim-runnable quickstart. Copy this file or run: python -m witness.quickstart

Requires env:
  WITNESS_BOLT       bolt endpoint, default bolt://127.0.0.1:17687
  WITNESS_TOKEN_FILE path to a file containing only the auth token (required)
  WITNESS_NS         namespace, default witness-quickstart-demo

Prints and asserts before / after / undo at each step. Exit nonzero on any failed assertion."""
from __future__ import annotations

import asyncio
import os
import sys

from witness.client import WitnessClient
from witness.extraction import ExtractionResult, ExtractedEntity, ExtractedRelation
from witness.maintenance import Overlay, empty_overlay


class ToyExtractor:
    """Deterministic toy domain: 'X works at Y' sentences. Replace with your own adapter."""

    def extract(self, text, *, source_id):
        entities, relations = [], []
        cursor = 0
        for segment in text.split('.'):
            segment_start = cursor
            cursor += len(segment) + 1
            sent = segment.strip()
            if ' works at ' in sent:
                person, org = (x.strip() for x in sent.split(' works at '))
                start = segment_start + (len(segment) - len(segment.lstrip()))
                entities.append(ExtractedEntity('Person', person.lower(), person))
                entities.append(ExtractedEntity('Org', org.lower(), org))
                relations.append(ExtractedRelation(
                    person.lower(), 'Person', 'WORKS_AT', org.lower(), 'Org',
                    quote=sent, start_offset=start, end_offset=start + len(sent)))
        return ExtractionResult(tuple(entities), tuple(relations))


async def main() -> int:
    token_file = os.environ.get('WITNESS_TOKEN_FILE')
    if not token_file:
        print('set WITNESS_TOKEN_FILE to a file containing your HydraDB auth token', file=sys.stderr)
        return 2
    token = open(token_file).read().strip()
    bolt = os.environ.get('WITNESS_BOLT', 'bolt://127.0.0.1:17687')
    ns = os.environ.get('WITNESS_NS', 'witness-quickstart-demo')

    c = WitnessClient(bolt, token, ns)
    text = 'Ada works at Initech. Ada works at Globex. Grace works at Initech.'
    r1 = await c.ingest_text(text, source_id='doc-1', extractor=ToyExtractor())
    r2 = await c.ingest_text(text, source_id='doc-1', extractor=ToyExtractor())
    print(f"ingest: {r1['entities']} entities {r1['relations']} relations; re-ingest idempotent: {r2}")
    assert r1 == r2, 'idempotent re-ingest must produce identical counts'

    from selfgraph.ids import entity_id
    grace, ada = entity_id('Person', 'grace'), entity_id('Person', 'ada')
    coll = {'collection_id': 'grace-not-ada', 'constraints': [
        {'clause_id': 'pos', 'seed_id': grace, 'predicate': 'WORKS_AT', 'operator': 'and', 'group': 'main'},
        {'clause_id': 'neg', 'seed_id': ada, 'predicate': 'WORKS_AT', 'operator': 'not', 'group': 'main'},
    ]}
    before = await c.execute(coll)
    print(f"before: {len(before['matches'])} matches (Initech is excluded because Ada works there)")
    assert len(before['matches']) == 0

    ada_coll = {'collection_id': 'ada-orgs', 'constraints': [
        {'clause_id': 'cl', 'seed_id': ada, 'predicate': 'WORKS_AT', 'operator': 'and', 'group': 'main'}]}
    res_ada = await c.execute(ada_coll)
    pos_before = res_ada  # nonempty positive-only baseline for the exact undo proof comparison
    ini = entity_id('Org', 'initech')
    step = next(m['proof_paths'][0]['steps'][0] for m in res_ada['matches'] if m['entity_id'] == ini)
    rid = step['assertion_id']
    print(f"correcting: retracting Ada's Initech assertion")
    print(f"  exact source: \"{step['excerpt']}\" chars {step['start_offset']}..{step['end_offset']} of doc-1")

    ov = Overlay(overlay_id='correction-1')
    ov.withdrawn_assertions.add(rid)
    imp = await c.impact([coll], ov)
    added = [x['entity_id'] for a in imp['affected'] for x in a['difference']['added']]
    print(f"after: unseen winner surfaced — {added}")
    assert ini in added, 'Initech must newly match once the exclusion loses support'
    assert not imp['rerun_all_mismatches'], 'oracle validation must be clean'

    undo = await c.execute(coll, empty_overlay())
    print(f"undo: {len(undo['matches'])} matches — baseline restored exactly")
    assert len(undo['matches']) == len(before['matches'])

    # exact proof restoration on the nonempty positive-only collection, keyed on the ACTUAL
    # support tuples — evidence id, source id+version, quote, offsets — via the same
    # fingerprint the maintenance oracle uses. the withdrawal must observably change the
    # baseline first; undo must restore it exactly, and every support row must carry
    # nonempty ids and versions.
    from witness.maintenance import fingerprint_result
    pos_base_fp = fingerprint_result(pos_before)
    assert pos_base_fp, 'positive baseline must be nonempty for the undo proof check'
    for eid, rows in pos_base_fp.items():
        assert rows, f'{eid} baseline proof empty'
        for _rid, sups in rows:
            assert sups, f'{eid} proof step has no support rows'
            for ev in sups:
                assert ev[0] and ev[3], f'{eid} support missing evidence id or source version: {ev}'
                assert ev[4] is not None and ev[5] is not None, f'{eid} support missing quote/offsets'
    ov_pos = Overlay(overlay_id='correction-1')
    ov_pos.withdrawn_assertions.add(rid)
    pos_during = await c.execute(ada_coll, ov_pos)
    during_fp = fingerprint_result(pos_during)
    assert during_fp != pos_base_fp, 'withdrawal must observably change the baseline — otherwise undo proves nothing'
    pos_undo = await c.execute(ada_coll, empty_overlay())
    pos_undo_fp = fingerprint_result(pos_undo)
    assert pos_undo_fp == pos_base_fp, (
        'undo fingerprints differ from baseline: '
        + str({k: (pos_base_fp.get(k), pos_undo_fp.get(k))
               for k in set(pos_base_fp) | set(pos_undo_fp)
               if pos_base_fp.get(k) != pos_undo_fp.get(k)}))
    print(f'undo proof receipt: {len(pos_undo_fp)} matches restored exactly — assertion id, evidence id, source id+version, quote and offsets all identical; withdrawal delta verified nonzero first')
    print('QUICKSTART PASS')
    return 0


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))
