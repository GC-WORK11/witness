#!/usr/bin/env python3
"""Create tiny synthetic HotpotQA-shaped parquet inputs for bounded smoke tests.

These are synthetic non-benchmark rows. They exercise mechanics only and are never
used as evidence about HotpotQA effectiveness.
"""
import argparse,json,os
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

def code(i):
 return chr(65+(i//676)%26)+chr(65+(i//26)%26)+chr(65+i%26)

def write_corpus(out,rows_per_shard=100,dim=1024):
 os.makedirs(os.path.join(out,'corpus'),exist_ok=True)
 rng=np.random.default_rng(731)
 n=6*rows_per_shard
 ids=[f'd{i:06d}' for i in range(n)]
 for shard in range(6):
  rows=[]
  for j in range(rows_per_shard):
   i=shard*rows_per_shard+j
   title=f'Smoke Entity {code(i)}'
   m1=(i+100)%n;m2=(i+200)%n
   alpha=' alpha beta bridge evidence.' if i>=20 else ' neutral filler coverage.'
   text=(f'{title} is a synthetic smoke document. It mentions Smoke Entity {code(m1)}; '
         f'it also mentions Smoke Entity {code(m2)}; every document carries zephyr for lexical retrieval.{alpha}')
   emb=(0.01*rng.standard_normal(dim)).astype(np.float32)
   # low-numbered docs form the dense neighborhood of smoke queries
   if i<20:emb[0]+=2.0
   emb[(i+1)%dim]+=0.5
   rows.append({'_id':ids[i],'title':title,'text':text,'metadata':{'url':'synthetic://smoke'},'emb':emb.tolist()})
  table=pa.Table.from_pylist(rows)
  pq.write_table(table,os.path.join(out,'corpus',f'{shard:04d}.parquet'),row_group_size=rows_per_shard)
 return ids

def write_queries(out,nq=4,dim=1024):
 os.makedirs(os.path.join(out,'queries'),exist_ok=True)
 rng=np.random.default_rng(977)
 rows=[]
 for qi in range(nq):
  emb=(0.01*rng.standard_normal(dim)).astype(np.float32);emb[0]+=2.0
  rows.append({'_id':f'qsmoke{qi}','text':'what alpha beta zephyr evidence','emb':emb.tolist()})
 pq.write_table(pa.Table.from_pylist(rows),os.path.join(out,'queries','dev.parquet'))
 return [r['_id'] for r in rows]

def write_qrels(path,qids):
 os.makedirs(os.path.dirname(path),exist_ok=True)
 rows=[]
 for q in qids:
  for d,s in [('d000100',1),('d000200',1)]:rows.append({'query_id':q,'corpus_id':d,'score':s})
 pq.write_table(pa.Table.from_pylist(rows),path)

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',default='data/smoke-hotpotqa/hotpotqa');ap.add_argument('--qrels-out',default='data/smoke-hotpotqa/scoring-qrels-dev.parquet');ap.add_argument('--rows-per-shard',type=int,default=100);a=ap.parse_args()
 ids=write_corpus(a.out,a.rows_per_shard);qids=write_queries(a.out);write_qrels(a.qrels_out,qids)
 print(json.dumps({'ok':True,'corpus_rows':len(ids),'queries':len(qids),'base':a.out,'qrels':a.qrels_out,'synthetic_only':True},sort_keys=True))
if __name__=='__main__':main()
