"""Offline development evaluation for QUEST validation: facet extraction + boolean parser vs gold.

This is the development loop; the production claim must reproduce through HydraDB.
"""
import os
import json, re, sys, zipfile
sys.path.insert(0, '/home/ubuntu/repos/witness')
from witness_engine.quest.facets import extract_facets
from witness_engine.queryparse import parse

def load_val():
    return [json.loads(l) for l in open(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/val.jsonl')]

def load_docs_subset(titles_needed):
    docs = {}
    with zipfile.ZipFile(os.environ.get('WITNESS_CHAIN_DIR', 'witness-chain-data') + '/data/quest/documents.zip') as z:
        with z.open('tmp/documents.jsonl') as f:
            for i, l in enumerate(f):
                o = json.loads(l)
                if o['title'] in titles_needed:
                    docs[o['title']] = (i, o['text'])
    return docs


def f1(pred, gold):
    pred, gold = set(pred), set(gold)
    if not pred and not gold:
        return 1.0, 1.0, 1.0
    if not pred or not gold:
        return 0.0, 0.0, 0.0
    tp = len(pred & gold)
    p = tp / len(pred)
    r = tp / len(gold)
    return (2 * p * r / (p + r) if p + r else 0.0), p, r


def match_clause(clause, docfacets, doctext, title):
    keys, residual = clause['keys'], clause['residual']
    ok = True
    for k in keys:
        if k in docfacets:
            continue
        # fallback: geo/nat/setting lexical containment in first 1500 chars
        val = k.split(':', 1)[1] if ':' in k else k
        if len(val) > 2 and val in doctext[:1500].lower():
            continue
        ok = False
        break
    if not ok:
        return False
    low = doctext[:2500].lower() + ' ' + title.lower()
    hits = sum(1 for w in residual if w in low)
    if residual:
        return hits / len(residual) >= 0.6
    return True


def main():
    rows = load_val()
    titles_needed = set()
    for r in rows[:60]:
        titles_needed.update(r['docs'])
    docs = load_docs_subset(titles_needed)
    # candidate universe: only gold docs + nothing else (oracle universe for extraction-quality measurement)
    facetcache = {}
    for t, (i, txt) in docs.items():
        facetcache[t] = set(k for k, _, _ in extract_facets(t, txt))
    out = []
    for r in rows[:60]:
        parsed = parse(r['query'])
        pred = []
        for t, (i, txt) in docs.items():
            pos = any(match_clause(c, facetcache[t], txt, t) for c in parsed['positive']) if parsed['positive'] else False
            neg = any(match_clause(c, facetcache[t], txt, t) for c in parsed['negative']) if parsed['negative'] else False
            if pos and not neg:
                pred.append(t)
        score = f1(pred, r['docs'])
        out.append({'query': r['query'][:70], 'pred': len(pred), 'gold': len(r['docs']),
                    'f1': round(score[0], 3), 'p': round(score[1], 3), 'r': round(score[2], 3),
                    'parsed_keys': [c['keys'] for c in parsed['positive']]})
    meanf1 = sum(x['f1'] for x in out) / len(out)
    print(json.dumps({'mean_f1_golduniverse': round(meanf1, 4), 'n': len(out)}, indent=1))
    for x in out[:20]:
        print(x['f1'], x['query'], '| pred', x['pred'], 'gold', x['gold'])

main()
