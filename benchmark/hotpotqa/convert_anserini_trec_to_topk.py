#!/usr/bin/env python3
"""Convert Anserini TREC run output to contracted JSONL candidates; preserve run order exactly."""
import argparse,json,hashlib,collections

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def main():
 ap=argparse.ArgumentParser();ap.add_argument('trec');ap.add_argument('out');a=ap.parse_args()
 rows=collections.defaultdict(list);bad=[]
 with open(a.trec,encoding='utf8') as f:
  for ln,line in enumerate(f,1):
   parts=line.split()
   if len(parts)<6:bad.append({'line':ln,'error':'short'});continue
   q,_,d,rank,score=parts[0],parts[1],parts[2],int(parts[3]),float(parts[4])
   if rank!=len(rows[q])+1:bad.append({'line':ln,'query_id':q,'error':'rank discontinuity'})
   rows[q].append((rank,d,score))
 with open(a.out,'w',encoding='utf8') as out:
  for q in sorted(rows):
   for rank,d,score in rows[q]:out.write(json.dumps({'query_id':q,'rank':rank,'doc_id':d,'score':score},separators=(',',':'))+'\n')
 meta={'input_sha256':shafile(a.trec),'output_sha256':shafile(a.out),'queries':len(rows),'rows':sum(map(len,rows.values())),'rank_count_distribution':dict(collections.Counter(map(len,rows.values()))),'bad_rows_first20':bad[:20],'ordering_note':'queries sorted lexically in JSONL conversion; within-query Anserini rank order preserved exactly'}
 print(json.dumps(meta,indent=2,sort_keys=True))
if __name__=='__main__':main()
