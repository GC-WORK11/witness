#!/usr/bin/env python3
"""Export compact frozen MuSiQue verification artifacts from the custody raw rankings.

This is a provenance/export tool, not the lightweight verifier. It reads the original
large JSONL rankings and official/dev inputs, then writes deterministic npz/json artifacts.
"""
import argparse,json,hashlib,sys
from pathlib import Path
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from musique_common import load_and_validate,content_id
from score_retrieval import ARMS,clusters

SENTINEL=np.uint16(65535)

def sha256_file(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def write_npz_sha(path,**arrays):
 tmp=path.with_suffix('.tmp.npz')
 np.savez_compressed(tmp,**arrays)
 h=sha256_file(tmp)
 final=path.with_name(path.name.replace('SHA256',h))
 tmp.rename(final)
 return final,h

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--run-dir',required=True);ap.add_argument('--input-dir',required=True);ap.add_argument('--official-jsonl',required=True);ap.add_argument('--outdir',required=True);a=ap.parse_args()
 out=Path(a.outdir);out.mkdir(parents=True,exist_ok=True)
 data=load_and_validate(a.input_dir,a.official_jsonl);official=data['official'];processed=data['processed'];qrels=data['qrels']
 # Canonical corpus ids are ascending sha256 content ids, as validated in input custody.
 cids=sorted({content_id(p['title'],p['paragraph_text']) for q in official for p in q['paragraphs']})
 if len(cids)!=21100:raise ValueError(f'corpus id count {len(cids)}')
 cidx={c:i for i,c in enumerate(cids)}
 qids=[q['id'] for q in official];qpos={q:i for i,q in enumerate(qids)}
 # Fixed-shape exact supports: validation shows max 4, min 2.
 rel=np.full((len(qids),4),65535,dtype=np.uint16);relcount=np.zeros(len(qids),dtype=np.uint8)
 for qi,q in enumerate(qids):
  ss=sorted(qrels[q],key=lambda c:cidx[c])
  relcount[qi]=len(ss)
  for j,c in enumerate(ss):rel[qi,j]=cidx[c]
 # Own 20 contexts in official paragraph order.
 own=np.full((len(qids),20),65535,dtype=np.uint16)
 for qi,(q,t) in enumerate(zip(official,processed)):
  for j,p in enumerate(q['paragraphs']):own[qi,j]=cidx[content_id(p['title'],p['paragraph_text'])]
 # Cluster index per query, preserving first occurrence order exactly as the original scorer.
 clu=clusters(official);cluster_index=np.zeros(len(qids),dtype=np.uint16)
 for ci,members in enumerate(clu):
  for q in members:cluster_index[qpos[q]]=ci
 # Frozen query/corpus mapping artifacts.
 meta={'schema_version':'musique-frozen-verification-v1','query_count':len(qids),'corpus_count':len(cids),'max_support':4,'sentinel':65535,'arms':list(ARMS.keys()),'source':'compact lossless score/rank export from custody raw JSONL rankings; score values are the exact float64 values parsed by the original scorer','test_access':'none'}
 (out/'query_ids.json').write_text(json.dumps(qids,separators=(',',':'))+'\n')
 (out/'corpus_content_ids.txt').write_text('\n'.join(cids)+'\n')
 qrel_path=write_npz_sha(out/'musique-qrels.SHA256.npz',qrels=rel,qrel_count=relcount,cluster_index=cluster_index)
 own_path=write_npz_sha(out/'musique-question-contexts.SHA256.npz',own_contexts=own)
 # Ranking arrays: concatenate all arms in one file, exact top100 rows. Missing lexical rows remain sentinel/NaN.
 ranking=np.full((len(ARMS),len(qids),100),65535,dtype=np.uint16);scores=np.full((len(ARMS),len(qids),100),np.nan,dtype=np.float64);present=np.zeros((len(ARMS),len(qids),100),dtype=np.bool_)
 qscoped=np.full((len(ARMS),len(qids),20),65535,dtype=np.uint16);qseen=np.zeros((len(ARMS),len(qids)),dtype=np.uint8)
 ownsets=[set(int(v) for v in row) for row in own]
 counts={}
 for ai,(arm,fn) in enumerate(ARMS.items()):
  cnt=np.zeros(len(qids),dtype=np.uint16)
  for line in open(Path(a.run_dir)/fn,encoding='utf8'):
   r=json.loads(line);rank=int(r['rank'])
   qi=qpos[r['query_id']];ci=cidx[r['content_id']]
   if ci in ownsets[qi] and qseen[ai,qi]<20:
    qscoped[ai,qi,qseen[ai,qi]]=ci;qseen[ai,qi]+=1
   if rank>100:continue
   j=rank-1
   ranking[ai,qi,j]=ci;scores[ai,qi,j]=float(r['score']);present[ai,qi,j]=True;cnt[qi]+=1
  counts[arm]=cnt
  if arm=='lexical':
   if np.any(cnt==0):raise ValueError('lexical zero-row query unexpected')
  elif np.any(cnt!=100):raise ValueError(f'{arm} count mismatch')
 rank_path=write_npz_sha(out/'musique-rankings-top100.SHA256.npz',ranking_content_index=ranking,scores=scores,present=present,qscoped_order=qscoped,qscoped_count=qseen)
 paths=[qrel_path[0],own_path[0],rank_path[0],out/'query_ids.json',out/'corpus_content_ids.txt']
 meta['depth100_rows_per_query']={arm:{'min':int(c.min()),'max':int(c.max())} for arm,c in counts.items()}
 meta['files']={p.name:{'sha256':sha256_file(p),'bytes':p.stat().st_size} for p in paths}
 (out/'frozen-export-manifest.json').write_text(json.dumps(meta,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'outdir':str(out),'files':meta['files'],'rows':{k:v['min'] for k,v in meta['depth100_rows_per_query'].items()}},sort_keys=True))
if __name__=='__main__':main()
