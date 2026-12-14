"""Build api/data/catalog-passages.jsonl for the full expansion inventory.

Reproducible input: scripts/catalog-quest-expansion-index.json + QUEST documents.zip.
"""
import json, os, sys, zipfile

CHAIN = os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data')
IDX = sorted(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'catalog-quest-expansion-index.json'))))
out_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(CHAIN, 'pkg-r18/api/data/catalog-passages.jsonl')
rows = 0
with zipfile.ZipFile(os.path.join(CHAIN, 'data/quest/documents.zip')) as z, open(out_path, 'w') as out:
    with z.open('tmp/documents.jsonl') as f:
        wanted = set(IDX)
        for i, line in enumerate(f):
            if i in wanted:
                o = json.loads(line)
                out.write(json.dumps({'idx': str(i), 'title': o['title'], 'text': o['text']}) + '\n')
                rows += 1
                if rows == len(IDX):
                    break
print(f'passages written: {rows} -> {out_path}')
