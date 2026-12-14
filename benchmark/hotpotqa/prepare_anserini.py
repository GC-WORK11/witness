#!/usr/bin/env python3
"""Prepare Anserini JSON collection shards and TSV topics from pinned HotpotQA parquet inputs."""
import argparse,json,glob,os
import pyarrow.parquet as pq

def write_collection(base,outdir,shards):
 os.makedirs(outdir,exist_ok=True)
 paths=sorted(glob.glob(base+'/corpus/*.parquet'))
 total=sum(pq.ParquetFile(p).metadata.num_rows for p in paths)
 per=(total+shards-1)//shards
 writers=[open(os.path.join(outdir,f'part{si:02d}.jsonl'),'w',encoding='utf8') for si in range(shards)]
 pos=0
 try:
  for shard in paths:
   f=pq.ParquetFile(shard)
   for batch in f.iter_batches(batch_size=10000,columns=['_id','title','text']):
    ids=batch.column(0).to_pylist();titles=batch.column(1).to_pylist();texts=batch.column(2).to_pylist()
    for docid,title,text in zip(ids,titles,texts):
     si=min(pos//per,shards-1)
     writers[si].write(json.dumps({'id':docid,'contents':text or '','title':title or ''},separators=(',',':'))+'\n')
     pos+=1
 finally:
  for w in writers:w.close()
 return total

def write_topics(base,outdir,include_test=False):
 os.makedirs(outdir,exist_ok=True)
 if include_test:raise ValueError('test access is forbidden in this reproduction harness')
 splits=['train','dev']
 for split in splits:
  t=pq.read_table(base+f'/queries/{split}.parquet',columns=['_id','text'])
  with open(os.path.join(outdir,f'{split}.tsv'),'w',encoding='utf8') as w:
   for r in t.to_pylist():w.write(str(r['_id'])+'\t'+str(r['text']).replace('\t',' ').replace('\n',' ')+'\n')

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--base',default='data/beir-cohere/hotpotqa');ap.add_argument('--out',default='data/anserini-hotpotqa');ap.add_argument('--shards',type=int,default=8);ap.add_argument('--include-test',action='store_true',help='forbidden; test access is never enabled in this harness');a=ap.parse_args()
 n=write_collection(a.base,a.out+'/collection-sharded',a.shards);write_topics(a.base,a.out+'/topics',a.include_test)
 print(json.dumps({'documents':n,'shards':a.shards,'out':a.out},sort_keys=True))
if __name__=='__main__':main()
