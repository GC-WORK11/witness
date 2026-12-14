"""Export a namespace's canonical content and compute a deterministic snapshot hash.
Sorted ids + revision/current/evidence tuples, sha256. Artifact per namespace.
Usage: export_namespace_snapshot.py <bolt-uri> <token-file> <namespace> <out.json>
"""
import asyncio, hashlib, json, sys

sys.path.insert(0, '/home/ubuntu/repos/witness')
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY, L_EVIDENCE, L_SOURCE, L_SOURCE_VERSION


async def main():
    uri, token_file, ns, out_path = sys.argv[1:5]
    token = open(token_file).read().strip()
    store = HydraDBStore(uri, auth=('neo4j', token), database='default')
    rows = []
    for label in (L_ENTITY, L_EVIDENCE, L_SOURCE, L_SOURCE_VERSION):
        cursor = None
        while True:
            kw = {'order_by': 'id', 'limit': 2000}
            if cursor:
                kw['id_gt'] = cursor
            batch = await store.match_nodes(ns, label, **kw)
            if not batch:
                break
            for r in batch:
                rows.append((label, r['id'], json.dumps(r, sort_keys=True, default=str)))
            cursor = batch[-1]['id']
            if len(batch) < 2000:
                break
    edges = await store.match_edges(ns, from_label=L_ENTITY, to_label=L_ENTITY, current_only=False, limit=100000)
    for e in edges:
        rows.append(('EDGE', e['props']['id'], json.dumps({'from': e['from_id'], 'type': e['type'], 'to': e['to_id'], 'props': e['props']}, sort_keys=True, default=str)))
    rows.sort()
    h = hashlib.sha256()
    for label, rid, payload in rows:
        h.update(label.encode() + b'|' + rid.encode() + b'|' + payload.encode() + b'\n')
    digest = h.hexdigest()
    out = {'namespace': ns, 'sha256': digest, 'rows': len(rows),
           'snapshot_id': f'published:{ns}:export-{digest[:16]}'}
    json.dump(out, open(out_path, 'w'), indent=1)
    print(json.dumps(out))
    await store.close()

asyncio.run(main())
