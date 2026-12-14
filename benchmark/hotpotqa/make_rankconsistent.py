#!/usr/bin/env python3
"""Rewrite a JSONL ranking with monotone synthetic scores that exactly preserve explicit ranks."""
import argparse,json,collections
def load(path):
 out=collections.defaultdict(list)
 with open(path,encoding='utf8') as f:
  for line in f:
   r=json.loads(line);out[r['query_id']].append((int(r['rank']),str(r['doc_id']),float(r['score'])))
 return {q:sorted(v) for q,v in out.items()}
ap=argparse.ArgumentParser();ap.add_argument('input');ap.add_argument('output');a=ap.parse_args()
rows=load(a.input)
with open(a.output,'w') as w:
 for q in sorted(rows):
  for rank,d,s in rows[q]:
   w.write(json.dumps({'query_id':q,'rank':rank,'doc_id':d,'score':float(1001-rank)},separators=(',',':'))+'\n')
