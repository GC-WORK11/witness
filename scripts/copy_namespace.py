"""Copy a complete namespace verbatim between HydraDB stores (clean-rebuild repair path).
Reads every node label and every edge with pagination, writes verbatim with the
same ids and properties. Usage: python scripts/copy_namespace.py <src_bolt> <src_token_file> <dst_bolt> <dst_token_file> <namespace>"""
import asyncio, json, sys
from selfgraph.stores.hydradb import HydraDBStore

NODE_LABELS = ['Entity', 'Evidence', 'Source', 'SourceVersion', 'Chunk']
EDGE_PAIRS = [('Entity', 'Entity'), ('Source', 'SourceVersion'), ('SourceVersion', 'Chunk')]

async def paginate_nodes(store, ns, label):
    out = []
    last = None
    while True:
        kw = {'limit': 1000}
        if last is not None:
            kw['id_gt'] = last
        rows = await store.match_nodes(ns, label, **kw)
        if not rows:
            break
        out.extend(rows)
        last = rows[-1]['id']
        if len(rows) < 1000:
            break
    return out

async def paginate_edges(store, ns, fl, tl):
    out = []
    skip = 0
    while True:
        rows = await store.match_edges(ns, from_label=fl, to_label=tl, skip=skip, limit=1000)
        if not rows:
            break
        out.extend(rows)
        skip += len(rows)
        if len(rows) < 1000:
            break
    return out

async def main():
    src_bolt, src_tf, dst_bolt, dst_tf, ns = sys.argv[1:6]
    src = HydraDBStore(src_bolt, auth=('neo4j', open(src_tf).read().strip()), database='default')
    dst = HydraDBStore(dst_bolt, auth=('neo4j', open(dst_tf).read().strip()), database='default')
    await src.initialize()
    await dst.initialize()

    counts = {}
    for label in NODE_LABELS:
        nodes = await paginate_nodes(src, ns, label)
        counts[f'nodes:{label}'] = len(nodes)
        written = 0
        for i in range(0, len(nodes), 200):
            batch = [(n['id'], {k: v for k, v in n.items() if k != 'label'}) for n in nodes[i:i+200]]
            try:
                async with dst.transaction():
                    await dst.upsert_nodes(ns, label, batch)
                written += len(batch)
            except Exception as ex:
                print(f'  node batch {label} {i} error: {str(ex)[:150]}')
        print(f'{label}: copied {written}/{len(nodes)}')

    for fl, tl in EDGE_PAIRS:
        edges = await paginate_edges(src, ns, fl, tl)
        counts[f'edges:{fl}->{tl}'] = len(edges)
        written = 0
        errs = 0
        for i in range(0, len(edges), 100):
            batch = edges[i:i+100]
            rows = [(e['type'], e['from_id'], e['to_id'], dict(e.get('props') or {})) for e in batch]
            try:
                async with dst.transaction():
                    await dst.create_edges(ns, fl, tl, rows)
                written += len(rows)
            except Exception as ex:
                errs += 1
                if errs < 3:
                    print(f'  edge batch {fl}->{tl} {i} error: {str(ex)[:150]}')
        print(f'{fl}->{tl} edges: copied {written}/{len(edges)}')
    print(json.dumps(counts, indent=1))
    json.dump(counts, open('/tmp/copy-namespace-counts.json', 'w'))

asyncio.run(main())
