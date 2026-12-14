"""Parallel full-corpus facet extraction checkpoint. Output: JSONL {idx,title,facets:[keys]}."""
import os
import json, sys, zipfile
from multiprocessing import Pool
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.quest.facets import extract_facets

OUT = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/gate-002/quest-facets-v2.tmp.jsonl'

def work(chunk):
    res = []
    for idx, title, text in chunk:
        res.append({'idx': idx, 'title': title, 'facets': [k for k, _, _ in extract_facets(title, text)]})
    return res

def gen():
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            chunk = []
            for i, l in enumerate(f):
                o = json.loads(l)
                chunk.append((i, o['title'], o['text']))
                if len(chunk) >= 2000:
                    yield chunk
                    chunk = []
            if chunk:
                yield chunk

def main():
    with Pool(16) as p, open(OUT, 'w') as out:
        n = 0
        for res in p.imap(work, gen(), chunksize=1):
            for r in res:
                out.write(json.dumps(r) + '\n')
                n += 1
            if n % 20000 < 2000:
                print(n, flush=True)
    print('done', n)

main()
