#!/usr/bin/env python3
"""Exact blocked CPU float32 dot-product retrieval for BEIR HotpotQA precomputed embeddings."""
import argparse,os,json,hashlib,time,math

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def canon(obj):return json.dumps(obj,sort_keys=True,separators=(',',':')).encode()
def parse():
 ap=argparse.ArgumentParser();ap.add_argument('--split',required=True,choices=['train','dev']);ap.add_argument('--base',default='data/beir-cohere/hotpotqa');ap.add_argument('--cache',default='data/beir-cohere/hotpotqa/dense-cache');ap.add_argument('--out-prefix',required=True);ap.add_argument('--query-block',type=int,default=64);ap.add_argument('--topk',type=int,default=100);ap.add_argument('--blas-threads',type=int,default=16);ap.add_argument('--max-queries',type=int);ap.add_argument('--query-start',type=int,default=0);return ap.parse_args()
a=parse()
os.environ['OPENBLAS_NUM_THREADS']=str(a.blas_threads);os.environ['OMP_NUM_THREADS']=str(a.blas_threads);os.environ['MKL_NUM_THREADS']=str(a.blas_threads);os.environ['NUMEXPR_NUM_THREADS']=str(a.blas_threads)
import numpy as np,pyarrow.parquet as pq,pickle

def load_queries(path,start=0,maxq=None):
 f=pq.ParquetFile(path);ids=[];embs=[]
 want=maxq if maxq is not None else f.metadata.num_rows
 end=min(f.metadata.num_rows,start+want)
 # single row group in these query files; decode then slice
 t=pq.read_table(path,columns=['_id','emb'])
 ids=t.column('_id').to_pylist()[start:end];embs=np.asarray(t.column('emb').to_pylist()[start:end],dtype=np.float32)
 return ids,embs

def exact_order(indices,scores,ids):
 return sorted(indices,key=lambda i:(-float(scores[i]),ids[i]))
def topk_exact(row,ids,k):
 # Exact top-k under score descending then lexical doc_id ascending. Boundary ties are
 # resolved by scanning the complete score row, not by trusting argpartition's arbitrary ties.
 if k>=len(row):return exact_order(range(len(row)),row,ids)
 cand=np.argpartition(row,-k)[-k:]
 cs=row[cand];thr=float(cs.min());ceq=int(np.count_nonzero(cs==thr));alleq=int(np.count_nonzero(row==thr))
 if alleq==ceq:
  return exact_order(cand,row,ids)
 greater=np.flatnonzero(row>thr)
 eq=np.flatnonzero(row==thr)
 need=k-len(greater)
 eqsel=sorted((int(i) for i in eq),key=lambda i:ids[i])[:need]
 return exact_order(list((int(i) for i in greater))+eqsel,row,ids)
def main():
 t0=time.time();qids,Q=load_queries(f'{a.base}/queries/{a.split}.parquet',a.query_start,a.max_queries)
 ids=pickle.load(open(f'{a.cache}/corpus-ids.pkl','rb'))
 C=np.load(f'{a.cache}/corpus-embeddings.float32.npy',mmap_mode='r')
 if len(ids)!=C.shape[0] or Q.shape[1]!=C.shape[1]:raise ValueError('shape mismatch')
 rows_path=a.out_prefix+'.topk.jsonl';config_path=a.out_prefix+'.config.json'
 nq=len(qids);k=a.topk;written=0;searcht=time.time();checksum=hashlib.sha256()
 with open(rows_path,'w',encoding='utf8') as out:
  for qs in range(0,nq,a.query_block):
   qe=min(nq,qs+a.query_block);qb=Q[qs:qe]
   S=np.matmul(qb,C.T)  # blocked shape: [query_block, dim] @ [dim, corpus_rows]
   cand=np.argpartition(S,-k,axis=1)[:,-k:]
   cs=np.take_along_axis(S,cand,axis=1)
   thr=cs.min(axis=1)
   ceq=np.count_nonzero(cs==thr[:,None],axis=1)
   alleq=np.count_nonzero(S==thr[:,None],axis=1)
   ambiguous=(alleq!=ceq)
   for bi in range(qe-qs):
    if ambiguous[bi]:
     order=topk_exact(S[bi],ids,k)
    else:
     order=exact_order(cand[bi],S[bi],ids)
    qid=qids[qs+bi]
    for rank,di in enumerate(order[:k],1):
     line=json.dumps({'query_id':qid,'rank':rank,'doc_id':ids[di],'score':float(S[bi,di])},separators=(',',':'))+'\n'
     checksum.update(line.encode());out.write(line)
   written+=qe-qs
   if written%(a.query_block*10)==0 or qe==nq:print('queries',written,'elapsed',round(time.time()-searcht,1),flush=True)
   del S
 search_seconds=time.time()-searcht
 cacheman=json.load(open(f'{a.cache}/manifest.json'))
 config={'schema_version':'ic006-beir-hotpotqa-dense-retrieval-config-v1','created_epoch':time.time(),'split':a.split,'query_start':a.query_start,'query_count':nq,'corpus_rows':int(C.shape[0]),'dim':int(C.shape[1]),'topk':k,'similarity':'float32 dot product','blocked_matmul_shape':f'max [{a.query_block},{Q.shape[1]}] @ [{Q.shape[1]},{C.shape[0]}]; final partial block used when query count is not divisible','query_block':a.query_block,'blas_threads':a.blas_threads,'tie_policy':'score descending, then doc_id ascending as Python/UTF-8 string ordering; boundary ties resolved by full-row scan','score_serialization':'Python JSON serialization of float32 score widened exactly to Python float','search_seconds':search_seconds,'queries_per_second':nq/search_seconds,'rows_path':rows_path,'rows_sha256':shafile(rows_path),'rows_stream_sha256':checksum.hexdigest(),'cache_manifest_sha256':shafile(f'{a.cache}/manifest.json'),'inputs':{'query_parquet_sha256':shafile(f'{a.base}/queries/{a.split}.parquet'),'corpus_embedding_cache_sha256':cacheman['embedding_cache']['sha256'],'corpus_id_map_sha256':cacheman['id_map']['sha256']},'hardware_note':'exact CPU blocked matmul; BLAS thread environment fixed before numpy import','script_sha256':shafile(__file__)}
 open(config_path,'w').write(json.dumps(config,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'queries':nq,'seconds':search_seconds,'qps':nq/search_seconds,'rows_sha256':config['rows_sha256'],'config_sha256':shafile(config_path)},indent=2),flush=True)
if __name__=='__main__':main()
