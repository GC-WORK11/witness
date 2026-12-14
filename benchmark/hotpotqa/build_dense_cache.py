#!/usr/bin/env python3
"""Build immutable local float32 embedding cache and original-ID row map for BEIR HotpotQA.
The positional row number is lookup metadata only; corpus identity remains original doc_id.
"""
import argparse,json,hashlib,time,os,glob
import pyarrow.parquet as pq
import numpy as np

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--base',default='data/beir-cohere/hotpotqa');ap.add_argument('--out',default='data/beir-cohere/hotpotqa/dense-cache');a=ap.parse_args()
 os.makedirs(a.out,exist_ok=True)
 shards=sorted(glob.glob(a.base+'/corpus/*.parquet'))
 meta=[]
 total=0;dim=None
 for p in shards:
  f=pq.ParquetFile(p);total+=f.metadata.num_rows
  # inspect first row group dimension
  b=next(f.iter_batches(batch_size=1,columns=['emb']));d=len(b.column(0)[0].as_py())
  dim=d if dim is None else dim
  if d!=dim:raise ValueError('dimension mismatch')
  meta.append({'path':p,'rows':f.metadata.num_rows,'sha256':shafile(p)})
 print('allocating',total,dim,flush=True)
 t0=time.time()
 embpath=os.path.join(a.out,'corpus-embeddings.float32.npy')
 # Write the final .npy as a memory-mapped file while decoding instead of allocating the
 # entire matrix in anonymous memory first. open_memmap emits the same v1.0 header/data
 # bytes as np.save for C-order float32 arrays. File-backed dirty pages can still appear
 # in VmRSS; the memory benefit is kernel reclaimability/writeback rather than a low RSS reading.
 arr=np.lib.format.open_memmap(embpath,mode='w+',dtype=np.float32,shape=(total,dim))
 ids=[];off=0
 for p in shards:
  f=pq.ParquetFile(p);st=time.time();sn=0
  for b in f.iter_batches(batch_size=10000,columns=['_id','emb']):
   idcol=b.column(0).to_pylist();n=len(idcol)
   flat=b.column(1).flatten().to_numpy(zero_copy_only=False).astype(np.float32,copy=False)
   arr[off:off+n,:]=flat.reshape(n,dim)
   ids.extend(idcol);off+=n;sn+=n
   if sn%100000==0:print(os.path.basename(p),sn,'elapsed',round(time.time()-st,1),flush=True)
  print('done shard',p,sn,flush=True)
 assert off==total and len(ids)==total
 arr.flush();del arr
 import pickle
 ids_pkl_path=os.path.join(a.out,'corpus-ids.pkl')
 with open(ids_pkl_path,'wb') as pf: pickle.dump(ids,pf,protocol=4)
 idpath=os.path.join(a.out,'corpus-id-map.jsonl')
 with open(idpath,'w',encoding='utf8') as f:
  pos=0
  for mi,m in enumerate(meta):
   for j in range(m['rows']):
    f.write(json.dumps({'row_order':pos,'shard':os.path.basename(m['path']),'row_in_shard':j,'doc_id':ids[pos]},separators=(',',':'))+'\n');pos+=1
 manifest={'schema_version':'ic006-beir-hotpotqa-dense-cache-v1','created_epoch':time.time(),'seconds':time.time()-t0,'rows':total,'dim':dim,'dtype':'float32 row-major C-order','source_revision':'f018922a46a51388348a307ec2fef28019a33026','shards':meta,'embedding_cache':{'path':embpath,'bytes':os.path.getsize(embpath),'sha256':shafile(embpath)},'id_map':{'path':idpath,'bytes':os.path.getsize(idpath),'sha256':shafile(idpath)},'corpus_ids_pickle':{'path':ids_pkl_path,'bytes':os.path.getsize(ids_pkl_path),'sha256':shafile(ids_pkl_path)},'identity_policy':'doc_id is the original BEIR/Cohere _id string; row_order is positional lookup metadata only and is never a replacement identifier'}
 mp=os.path.join(a.out,'manifest.json');open(mp,'w').write(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'rows':total,'dim':dim,'seconds':manifest['seconds'],'manifest_sha256':shafile(mp),'embedding_sha256':manifest['embedding_cache']['sha256'],'idmap_sha256':manifest['id_map']['sha256']},indent=2),flush=True)
if __name__=='__main__':main()
