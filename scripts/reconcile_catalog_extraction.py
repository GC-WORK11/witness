"""Reconcile stored catalog assertions against the current FilmCreditExtractor.

Stale-parser repair path: when an older extractor build wrote relations the current
parser would not produce, re-ingest cannot retire them — the same source text yields
the same SourceVersion id, so insert is an idempotent no-op and the stale assertion
stays current. This script closes that gap without hand-editing rows:

1. For every Source in the namespace whose SourceVersion metadata carries a
   line_index into the QUEST documents.zip corpus, re-run the CURRENT extractor.
2. Collect every current relation that cites this source via Evidence.target_id.
3. Any relation the current parser does not produce is stale-parser residue:
   - sole-source relation  -> relations.delete (removes all versions, resettles)
   - multi-source relation -> delete only this source's stale Evidence rows; the
     other sources' support stays, matching incremental source-replacement semantics.

Usage: python scripts/reconcile_catalog_extraction.py <bolt> <token_file> <namespace> <documents.zip> [--apply]
Default is a dry run: prints the stale set without writing.
"""
import asyncio, json, sys, zipfile

sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.extractors import FilmCreditExtractor
from selfgraph import SelfGraph
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph.ids import relation_id

BOLT = sys.argv[1]
TOKEN = open(sys.argv[2]).read().strip()
NS = sys.argv[3]
DOCS_ZIP = sys.argv[4]
APPLY = '--apply' in sys.argv


class _Doc:
    def __init__(self, text, metadata):
        self.text = text
        self.metadata = metadata


async def paged(store, label, equals):
    out, last = [], None
    while True:
        rows = await store.match_nodes(NS, label, equals=equals, order_by='id',
                                       id_gt=last, limit=200)
        out.extend(rows)
        if len(rows) < 200:
            return out
        last = rows[-1]['id']


async def main():
    docs = {}
    with zipfile.ZipFile(DOCS_ZIP) as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, line in enumerate(f):
                docs[i] = json.loads(line)

    s = HydraDBStore(BOLT, auth=('neo4j', TOKEN), database='default')
    g = SelfGraph(store=s, extractor=FilmCreditExtractor(), namespace=NS)
    await g.initialize()
    ex = FilmCreditExtractor()

    svs = await paged(s, 'SourceVersion', None)
    indexed = []
    for sv in svs:
        meta = json.loads(sv.get('metadata_json') or '{}')
        idx = meta.get('line_index')
        sid = sv.get('source_id')
        if isinstance(idx, int) and idx in docs and isinstance(sid, str) and sid.startswith('catalog-'):
            indexed.append((sid, idx))
    print('indexed catalog sources:', len(indexed), flush=True)

    total_stale_rel = total_stale_ev = 0
    stale_detail = []
    for sid, idx in sorted(indexed):
        o = docs[idx]
        doc = _Doc(o['text'], {'title': o['title'], 'extractor_source_id': sid})
        extraction = await ex.extract(doc)
        expected = {relation_id(r.from_entity, r.type, r.to_entity) for r in extraction.relations}

        evs = await paged(s, 'Evidence', {'source_id': sid})
        by_rel = {}
        for e in evs:
            tid = e.get('target_id') or ''
            if tid.startswith('relation:'):
                by_rel.setdefault(tid, []).append(e)

        for rid, rows in sorted(by_rel.items()):
            if rid in expected:
                continue
            other_sources = {e.get('source_id') for e in
                             await s.match_nodes(NS, 'Evidence', equals={'target_id': rid}, limit=50)} - {sid}
            if other_sources:
                if APPLY:
                    for e in rows:
                        await s.delete_nodes_by(NS, 'Evidence', equals={'id': e['id']})
                total_stale_ev += len(rows)
                stale_detail.append((sid, rid, f'dropped {len(rows)} stale evidence rows; kept {sorted(other_sources)}'))
            else:
                if APPLY:
                    await g.relations.delete(rid)
                total_stale_rel += 1
                stale_detail.append((sid, rid, 'deleted sole-source stale relation'))

    for sid, rid, note in stale_detail:
        print('STALE', sid, rid, '-', note)
    print(('APPLIED' if APPLY else 'DRY-RUN'),
          f'{total_stale_rel} stale relations, {total_stale_ev} stale evidence rows', flush=True)
    await g.close()


asyncio.run(main())
