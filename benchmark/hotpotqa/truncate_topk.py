#!/usr/bin/env python3
"""Truncate an already exact top-k JSONL ranking to a smaller canonical prefix."""
import argparse,json,collections,hashlib
def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('input');ap.add_argument('output');ap.add_argument('--topk',type=int,default=100);a=ap.parse_args()
 rows=collections.defaultdict(list)
 for line in open(a.input,encoding='utf8'):
  r=json.loads(line)
  if int(r['rank'])<=a.topk:rows[str(r['query_id'])].append(r)
 with open(a.output,'w',encoding='utf8') as w:
  for q in sorted(rows):
   rs=sorted(rows[q],key=lambda x:int(x['rank']))
   if len(rs)!=a.topk or [int(x['rank']) for x in rs]!=list(range(1,a.topk+1)):raise ValueError(f'cannot form canonical top{a.topk} for {q}')
   for r in rs:w.write(json.dumps({'query_id':q,'rank':int(r['rank']),'doc_id':r['doc_id'],'score':float(r['score'])},separators=(',',':'))+'\n')
 print(json.dumps({'input_sha256':shafile(a.input),'output_sha256':shafile(a.output),'queries':len(rows),'topk':a.topk},sort_keys=True))
if __name__=='__main__':main()
