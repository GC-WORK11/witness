from __future__ import annotations

import sqlite3
from typing import Any

from .maintenance import Constraint, Overlay, constraint_candidates, fingerprint_result


async def materialize_constraints(store, ns: str, collections: list[dict[str, Any]], overlay: Overlay):
    con = sqlite3.connect(':memory:')
    con.execute('create table relations (assertion_id text primary key, from_id text, predicate text, to_id text)')
    con.execute('create table evidence (evidence_id text, assertion_id text, source_id text, quote text, start_offset integer, end_offset integer)')
    con.execute('create index idx_rel_from_pred on relations(from_id, predicate, to_id)')
    con.execute('create index idx_ev_assertion on evidence(assertion_id)')
    constraints = [Constraint(**c) for coll in collections for c in coll['constraints']]
    for c in constraints:
        candidates = await constraint_candidates(store, ns, c, overlay)
        for to_id, row in candidates.items():
            for step in row['proof_steps']:
                con.execute('insert or ignore into relations values (?,?,?,?)', (step['assertion_id'], step['subject_id'], step['predicate'], step['object_id']))
                for ev in step['support']:
                    con.execute('insert or ignore into evidence values (?,?,?,?,?,?)', (ev['evidence_id'], step['assertion_id'], ev['source_id'], ev['quote'], ev['start_offset'], ev['end_offset']))
    con.commit()
    return con


def sql_execute(con, collection: dict[str, Any]) -> dict[str, Any]:
    constraints = [Constraint(**c) for c in collection['constraints']]
    groups = sorted({c.group for c in constraints if c.operator == 'and'})
    union = {}
    for group in groups or ['main']:
        positives = [c for c in constraints if c.operator == 'and' and c.group == group]
        if not positives:
            continue
        aliases = [f'r{i}' for i in range(len(positives))]
        selects = ', '.join(f'{a}.assertion_id' for a in aliases)
        sql = f"select r0.to_id, {selects} from relations r0 " + ' '.join(
            f'join relations {a} on {a}.to_id = r0.to_id' for a in aliases[1:]
        ) + ' where ' + ' and '.join(f'{a}.from_id = ? and {a}.predicate = ?' for a in aliases)
        params = []
        for c in positives:
            params.extend([c.seed_id, c.predicate])
        for row in con.execute(sql, params):
            union.setdefault(row[0], set()).update(row[1:])
    for c in [c for c in constraints if c.operator == 'not']:
        for eid in list(union):
            hit = con.execute('select assertion_id from relations where from_id=? and predicate=? and to_id=? limit 1', (c.seed_id, c.predicate, eid)).fetchone()
            if hit:
                del union[eid]
    return {eid: sorted(vals) for eid, vals in sorted(union.items())}


async def compare_indexed_sql(store, ns: str, collections: list[dict[str, Any]], before: list[dict[str, Any]], after: list[dict[str, Any]], overlay: Overlay):
    con = await materialize_constraints(store, ns, collections, overlay)
    rows = []
    all_equal = True
    for coll, b, a in zip(collections, before, after):
        expected = sorted(fingerprint_result(a))
        observed = sql_execute(con, coll)
        equal = expected == sorted(observed)
        all_equal &= equal
        rows.append({'collection_id': coll['collection_id'], 'sql_matches': sorted(observed), 'engine_matches': expected, 'equal': equal})
    con.close()
    return {'indexed_sql_equal': all_equal, 'rows': rows}
