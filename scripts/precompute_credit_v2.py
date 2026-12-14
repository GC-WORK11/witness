"""Offline credit-extraction precompute: runs FilmCreditExtractor over the full
QUEST corpus into a JSONL artifact with zero graph writes. Resumable per chunk.
The replay into quest-full-v2 happens later on a quiescent writer in small
idempotent batches, verified by readback before publication."""
import os
import asyncio, json, sys, time, zipfile
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.extractors import FilmCreditExtractor
from selfgraph.models import ParsedDocument

OUT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/credit-v2-precompute.jsonl'
CHUNK = 2000

async def one(ex, i, row):
    try:
        ext = await ex.extract(ParsedDocument(text=row['text'], media_type='text/plain',
                                              metadata={'title': row['title'], 'extractor_source_id': f'quest-doc-{i}'}))
        rels = [{'from': r.from_entity, 'type': r.type, 'to': r.to_entity,
                 'evidence': [{'quote': getattr(ev, 'quote', None), 'start': getattr(ev, 'start_offset', None),
                               'end': getattr(ev, 'end_offset', None)} for ev in (r.evidence or [])]}
                for r in ext.relations]
        ents = [{'id': e.id, 'type': e.type, 'name': e.name} for e in ext.entities]
        return {'idx': i, 'title': row['title'], 'entities': ents, 'relations': rels}
    except Exception as e:
        return {'idx': i, 'title': row['title'], 'error': str(e)[:200]}

async def main():
    done = 0
    try:
        with open(OUT) as f:
            done = sum(1 for _ in f)
    except FileNotFoundError:
        pass
    print('resuming at', done, flush=True)
    ex = FilmCreditExtractor()
    t0 = time.perf_counter()
    n = 0
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z, open(OUT, 'a') as out:
        with z.open('tmp/documents.jsonl') as f:
            batch = []
            for i, line in enumerate(f):
                if i < done:
                    continue
                batch.append((i, json.loads(line)))
                if len(batch) >= 64:
                    res = await asyncio.gather(*[one(ex, i2, r) for i2, r in batch])
                    for r in res:
                        out.write(json.dumps(r) + '\n')
                    n += len(batch)
                    batch = []
                    if n % CHUNK < 64:
                        el = time.perf_counter() - t0
                        print(f'precompute {done + n} elapsed {el:.0f}s rate {n/max(el,1):.0f}/s', flush=True)
            if batch:
                res = await asyncio.gather(*[one(ex, i2, r) for i2, r in batch])
                for r in res:
                    out.write(json.dumps(r) + '\n')
                n += len(batch)
    print('PRECOMPUTE-DONE', done + n, flush=True)

asyncio.run(main())
