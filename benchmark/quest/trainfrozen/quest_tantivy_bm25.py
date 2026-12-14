#!/usr/bin/env python3
"""Tantivy BM25 preflight for QUEST. Lexical control only; not a matched neural RAG claim."""
import argparse, json, re, shutil, time, zipfile
from pathlib import Path
import tantivy

TOKEN=re.compile(r"[\w]+",re.UNICODE)
STOP=set('a an and are as at be but by for from in is it of on or that the to was were with without not also both'.split())

def schema():
 b=tantivy.SchemaBuilder()
 b.add_unsigned_field('row_id',stored=True,indexed=False,fast=True)
 b.add_text_field('title',stored=True)
 b.add_text_field('text',stored=False)
 return b.build()

def build(index_dir,zip_path,heap=2_000_000_000,threads=8,duplicates_json=None):
 p=Path(index_dir)
 if p.exists(): shutil.rmtree(p)
 p.mkdir(parents=True)
 idx=tantivy.Index(schema(),str(p),reuse=False)
 writer=idx.writer(heap,threads)
 z=zipfile.ZipFile(zip_path); info=z.infolist()[0]; n=0; skipped=0; t=time.time(); dup=set()
 if duplicates_json:dup={int(x[0]) for x in json.load(open(duplicates_json))}
 with z.open(info) as f:
  for line_idx,line in enumerate(f):
   if line_idx in dup:skipped+=1;continue
   r=json.loads(line); d=tantivy.Document(); d.add_unsigned('row_id',line_idx); d.add_text('title',r['title']); d.add_text('text',r['text']); writer.add_document(d); n+=1
   if n%25000==0: print('added',n,'elapsed',round(time.time()-t,1),flush=True)
 print('committing',n,flush=True); writer.commit(); idx.reload()
 meta={'rows':n,'quarantined_duplicate_rows':skipped,'seconds':time.time()-t,'source_member':info.filename,'source_member_bytes':info.file_size,'tantivy_version':str(tantivy.__version__)}
 (p/'build-meta.json').write_text(json.dumps(meta,indent=2)+'\n')
 print('build_complete',json.dumps(meta),flush=True)

def terms(q,stop=False):
 ts=[x.lower() for x in TOKEN.findall(q)]
 if stop: ts=[x for x in ts if x not in STOP]
 out=[]
 for x in ts:
  if len(x)>1 and x not in out: out.append(x)
 return out

def retrieve(idx,searcher,q,limit=128,mode='stop',title_boost=8.0):
 ts=terms(q,stop=(mode=='stop'))
 if not ts: ts=terms(q,False)
 # Whitespace-separated parsed terms are disjunctive in tantivy. Inputs are pre-tokenized,
 # so query-language punctuation and Boolean operators from the original question cannot execute.
 qq,errors=idx.parse_query_lenient(' '.join(ts),['title','text'],field_boosts={'title':title_boost,'text':1.0})
 res=searcher.search(qq,limit=limit,count=False)
 rows=[]; seen=set()
 for score,addr in res.hits:
  doc=searcher.doc(addr).to_dict(); title=doc['title'][0]; row_id=doc['row_id'][0]
  if title in seen: continue
  seen.add(title); rows.append({'title':title,'row_id':row_id,'score':score})
 return rows,errors

def metrics(gold,pred):
 P=[];R=[];F=[];exact=0; recall100=[]
 for g,p,r100 in zip(gold,pred,recall100 or []): pass
 for g,p in zip(gold,pred):
  gs=set(g); ps=set(p); tp=len(gs&ps)
  p0=tp/len(ps) if ps else 0; r0=tp/len(gs) if gs else 0; f0=2*p0*r0/(p0+r0) if tp else 0
  P.append(p0);R.append(r0);F.append(f0);exact+=gs==ps
 return {'precision':sum(P)/len(P),'recall':sum(R)/len(R),'f1':sum(F)/len(F),'exact_set_accuracy':exact/len(gold),'rows':len(gold)}

def run(index_dir,split_path,out_prefix,limit=128,answer_size=32,modes=('raw','stop'),title_boost=8.0):
 idx=tantivy.Index.open(index_dir); searcher=idx.searcher(); rows=[json.loads(x) for x in open(split_path,encoding='utf8')]
 result={'input':split_path,'rows':len(rows),'candidate_limit':limit,'answer_size':answer_size,'modes':{},'note':'direct Tantivy BM25 lexical retrieval; no reader, dense vectors, reranker, graph, or gold metadata at inference'}
 allout={}
 for mode in modes:
  preds=[]; cases=[]; t=time.time(); r100hits=[]
  for i,r in enumerate(rows):
   hits,errors=retrieve(idx,searcher,r['query'],limit,mode,title_boost)
   pred=[h['title'] for h in hits[:answer_size]]
   preds.append(pred); r100hits.append(len(set(r['docs'])&{h['title'] for h in hits})/len(set(r['docs'])))
   cases.append({'i':i,'query':r['query'],'domain':r.get('metadata',{}).get('domain'),'template':r.get('metadata',{}).get('template'),'gold':r['docs'],'prediction':pred,'top_hits':hits[:20],'parse_errors':errors})
  m=metrics([r['docs'] for r in rows],preds); m['seconds']=time.time()-t; m['mean_recall_at_candidate_limit']=sum(r100hits)/len(r100hits)
  result['modes'][mode]=m; allout[mode]=cases
  print(mode,json.dumps(m,sort_keys=True),flush=True)
 Path(str(out_prefix)+'.summary.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 Path(str(out_prefix)+'.rows.json').write_text(json.dumps(allout,indent=2,sort_keys=True)+'\n')

def main():
 p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True)
 b=sub.add_parser('build'); b.add_argument('index_dir'); b.add_argument('zip'); b.add_argument('--heap',type=int,default=2_000_000_000); b.add_argument('--threads',type=int,default=8); b.add_argument('--duplicates-json')
 r=sub.add_parser('run'); r.add_argument('index_dir'); r.add_argument('split'); r.add_argument('out_prefix'); r.add_argument('--limit',type=int,default=128); r.add_argument('--answer-size',type=int,default=32); r.add_argument('--title-boost',type=float,default=8.0)
 a=p.parse_args()
 if a.cmd=='build': build(a.index_dir,a.zip,a.heap,a.threads,a.duplicates_json)
 else: run(a.index_dir,a.split,a.out_prefix,a.limit,a.answer_size,title_boost=a.title_boost)
if __name__=='__main__': main()
