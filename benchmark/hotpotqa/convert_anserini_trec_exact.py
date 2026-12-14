#!/usr/bin/env python3
"""Convert Anserini TREC output to JSONL with exact score-desc/docID-asc tie ordering."""
import argparse,json,hashlib,collections

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def main():
 ap=argparse.ArgumentParser();ap.add_argument('trec');ap.add_argument('out');ap.add_argument('--hits',type=int,default=500);a=ap.parse_args()
 rows=collections.defaultdict(list);bad=[]
 with open(a.trec,encoding='utf8') as f:
  for ln,line in enumerate(f,1):
   parts=line.split()
   if len(parts)<6:bad.append({'line':ln,'error':'short'});continue
   q,d,ank,score=parts[0],parts[2],int(parts[3]),float(parts[4])
   if ank!=len(rows[q])+1:bad.append({'line':ln,'query_id':q,'error':'anserini rank discontinuity','rank':ank,'expected':len(rows[q])+1})
   rows[q].append((d,score))
 with open(a.out,'w',encoding='utf8') as out:
  for q in sorted(rows):
   # Total ordering required by benchmark contract. Python float arithmetic is exact for parsed values;
   # exact score ties are resolved lexically by doc_id before serialization.
   ordered=sorted(rows[q],key=lambda x:(-x[1],x[0]))[:a.hits]
   if len(ordered)!=a.hits:bad.append({'query_id':q,'error':'hit_count','actual':len(ordered),'expected':a.hits})
   for rank,(d,score) in enumerate(ordered,1):
    out.write(json.dumps({'query_id':q,'rank':rank,'doc_id':d,'score':score},separators=(',',':'))+'\n')
 meta={'input_sha256':shafile(a.trec),'output_sha256':shafile(a.out),'queries':len(rows),'rows':sum(min(len(v),a.hits) for v in rows.values()),'hits_expected_per_query':a.hits,'rank_count_distribution':dict(collections.Counter(min(len(v),a.hits) for v in rows.values())),'bad_rows_first20':bad[:20],'bad_row_count':len(bad),'ordering_note':'queries sorted lexically in JSONL; within-query score descending then doc_id ascending enforced for exact ties'}
 print(json.dumps(meta,indent=2,sort_keys=True))
if __name__=='__main__':main()
