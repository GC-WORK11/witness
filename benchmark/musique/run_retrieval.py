#!/usr/bin/env python3
"""One-shot frozen MuSiQue pooled-dev retrieval arms.

This script performs no gold/qrel loading and no answer scoring. It writes rankings,
evidence, provenance and validation receipts. Test inputs are never read.
"""
import argparse,hashlib,json,pickle,random,re,subprocess,time
from pathlib import Path

import numpy as np
import tantivy

from musique_common import *

TOKEN=re.compile(r"[\w]+",re.UNICODE)
BM25_STOP=set('a an and are as at be but by for from in is it of on or that the to was were with without not also both'.split())

def sha_bytes(b):return hashlib.sha256(b).hexdigest()
def sha_file(path):return sha256_file(path)

def bm25_terms(q,stop=True):
 ts=[x.lower() for x in TOKEN.findall(q)]
 if stop:ts=[x for x in ts if x not in BM25_STOP]
 out=[]
 for x in ts:
  if len(x)>1 and x not in out:out.append(x)
 return out

def build_bm25_index(corpus,index_dir):
 p=Path(index_dir)
 if p.exists():
  import shutil;shutil.rmtree(p)
 p.mkdir(parents=True)
 b=tantivy.SchemaBuilder();b.add_text_field('content_id',stored=True);b.add_text_field('title',stored=True);b.add_text_field('text',stored=False)
 schema=b.build();idx=tantivy.Index(schema,str(p),reuse=False);writer=idx.writer(500_000_000,1)
 for r in corpus:
  d=tantivy.Document();d.add_text('content_id',r['content_id']);d.add_text('title',r['title']);d.add_text('text',r['text']);writer.add_document(d)
 writer.commit();idx.reload()
 return idx

def lexical_retrieve(data,index_dir,out_path,limit=1000):
 idx=build_bm25_index(data['canonical'],index_dir);searcher=idx.searcher();rows=[];boundary_receipts=[];t=time.time()
 maxn=len(data['canonical'])
 for qrow in data['queries']:
  q=qrow['question'];ts=bm25_terms(q,True)
  if not ts:ts=bm25_terms(q,False)
  query,errors=idx.parse_query_lenient(' '.join(ts),['title','text'],field_boosts={'title':1.0,'text':1.0})
  res=searcher.search(query,limit=maxn,count=False)
  got=[];seen=set()
  for score,addr in res.hits:
   doc=searcher.doc(addr).to_dict();cid=doc['content_id'][0]
   if cid in seen:continue
   seen.add(cid);got.append((cid,float(score)))
  # Canonical exact-score ordering; content-id order is the anti-order-leakage tie rule.
  got.sort(key=lambda x:(-x[1],x[0]))
  boundary='exhausted_or_no_tie'
  if len(got)>limit:
   s1000=got[limit-1][1]
   tied=sum(1 for _cid,s in got if s==s1000)
   if tied>1:boundary=f'tie_group_at_cutoff_complete_in_full_match_scan size={tied}'
  boundary_receipts.append({'query_id':qrow['id'],'matched_rows':len(got),'boundary':boundary,'parse_errors':errors})
  for rank,(cid,s) in enumerate(got[:limit],1):rows.append({'query_id':qrow['id'],'rank':rank,'content_id':cid,'score':s})
 write_jsonl(out_path,canonical_rank_rows(rows,data['queries']))
 write_jsonl(str(out_path)+'.boundary.jsonl',canonical_query_rows(boundary_receipts,data['queries']))
 return rows,boundary_receipts,time.time()-t

def canonical_rank_rows(rows,official):
 qkey={q['id']:query_order_key(q['question']) for q in official}
 return sorted(rows,key=lambda r:(qkey[r['query_id']],int(r['rank'])))

def canonical_query_rows(rows,official):
 qkey={q['id']:query_order_key(q['question']) for q in official}
 return sorted(rows,key=lambda r:qkey[r['query_id']])

def by_query(rows):
 out={}
 for r in rows:out.setdefault(r['query_id'],[]).append(r)
 for q in out:
  out[q].sort(key=lambda r:int(r['rank']))
  if [int(x['rank']) for x in out[q]]!=list(range(1,len(out[q])+1)):raise ValueError(f'noncanonical ranks for {q}')
 return {q:[(x['content_id'],float(x['score'])) for x in rs] for q,rs in out.items()}

def dense_retrieve(data,out_path,limit=1000,gpu_receipt_path=None):
 qv=data['query_vectors'];cv=data['vectors'];t=time.time();scores=np.matmul(qv,cv.T)
 rows=[];par={'top1_mismatch':0,'top100_overlap_min':1.0,'max_abs_score_diff':0.0,'gpu_status':'not_requested'}
 # Stable sort over canonical corpus row order implements content-id tie order.
 for qi,qrow in enumerate(data['queries']):
  sc=scores[qi];order=np.argsort(-sc,kind='stable')[:limit]
  for rank,j in enumerate(order,1):rows.append({'query_id':qrow['id'],'rank':rank,'content_id':data['canonical'][int(j)]['content_id'],'score':float(sc[int(j)])})
 write_jsonl(out_path,canonical_rank_rows(rows,data['queries']))
 if gpu_receipt_path:
  par={'gpu_status':'cupy_unavailable','top1_mismatch':None,'top100_overlap_min':None,'max_abs_score_diff':None}
  try:
   import cupy as cp
   t0=time.time();gq=cp.asarray(qv);gc=cp.asarray(cv);gs=cp.matmul(gq,gc.T);cp.cuda.Stream.null.synchronize();gpu_seconds=time.time()-t0
   mism=0;overlaps=[];maxdiff=0.0
   for qi in range(qv.shape[0]):
    gsc=cp.asnumpy(gs[qi]);go=np.argsort(-gsc,kind='stable')[:limit];co=np.argsort(-scores[qi],kind='stable')[:limit]
    mism+=int(go[0]!=co[0]);overlaps.append(len(set(go.tolist())&set(co.tolist()))/limit);maxdiff=max(maxdiff,float(np.max(np.abs(gsc-scores[qi]))))
   nvs=subprocess.run(['nvidia-smi','--query-gpu=timestamp,name,driver_version,utilization.gpu,memory.used','--format=csv,noheader'],capture_output=True,text=True)
   par={'gpu_status':'pass','gpu_seconds':gpu_seconds,'top1_mismatch':mism,'top100_overlap_min':min(overlaps),'top100_overlap_mean':sum(overlaps)/len(overlaps),'max_abs_score_diff':maxdiff,'nvidia_smi':nvs.stdout.strip(),'timestamp_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
  except Exception as e:
   par={'gpu_status':'blocked:'+type(e).__name__,'error':str(e),'timestamp_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
  Path(gpu_receipt_path).write_text(json.dumps(par,indent=2,sort_keys=True)+'\n')
 return rows,time.time()-t

def fuse_normsum(dense,lex,alpha=.75,depth=1000):
 out={}
 for q in sorted(set(dense)|set(lex)):
  scores={}
  for rows,w in [(dense.get(q,[]),alpha),(lex.get(q,[]),1-alpha)]:
   if not rows:continue
   vals=[s for _d,s in rows];lo=min(vals);hi=max(vals)
   for d,s in rows:scores[d]=scores.get(d,0.0)+w*(1.0 if hi==lo else (s-lo)/(hi-lo))
  order=sorted(scores,key=lambda d:(-scores[d],d))[:depth]
  out[q]=[(d,scores[d]) for d in order]
 return out

def fuse_rrf(dense,lex,k=60,depth=1000):
 out={}
 for q in sorted(set(dense)|set(lex)):
  scores={}
  for rows in (dense.get(q,[]),lex.get(q,[])):
   for rank,(d,_s) in enumerate(rows,1):scores[d]=scores.get(d,0.0)+1.0/(k+rank)
  order=sorted(scores,key=lambda d:(-scores[d],d))[:depth]
  out[q]=[(d,scores[d]) for d in order]
 return out

def rows_from_mapping(mapping,official,depth):
 rows=[]
 for q,rs in mapping.items():
  for rank,(cid,s) in enumerate(rs[:depth],1):rows.append({'query_id':q,'rank':rank,'content_id':cid,'score':s})
 return canonical_rank_rows(rows,official)

def random_retrieve(data,out_path,depth=1000):
 corpus=[r['content_id'] for r in data['canonical']];rows=[]
 for qrow in data['queries']:
  seed=hashlib.sha256(('musique-random-v1\0'+qrow['question']).encode('utf8')).digest();rng=random.Random(seed);perm=rng.sample(corpus,len(corpus))
  for rank,cid in enumerate(perm[:depth],1):rows.append({'query_id':qrow['id'],'rank':rank,'content_id':cid,'score':float(len(corpus)-rank)})
 write_jsonl(out_path,canonical_rank_rows(rows,data['queries']))
 return rows

def build_graph(data,outdir):
 t=time.time();corpus=data['canonical'];titlemap={}
 for r in corpus:
  keys=[(r['title'],0)]
  sp=strip_parens(r['title'])
  if sp and len(sp)>=3 and sp!=r['title']:keys.append((sp,1))
  for key,via in keys:
   slot=titlemap.setdefault(key.lower(),{});slot[r['content_id']]=min(via,slot.get(r['content_id'],via))
 # At most six target rows per surface, sorted by content id as predeclared;
 # ntargets retains the pre-truncation unique target count, following Hotpot generation.
 titlemap={k:sorted((cid,via) for cid,via in v.items()) for k,v in titlemap.items()}
 fwd={};rev={};indeg={};edge_rows=[];quote_bad=[];lowered={}
 for r in corpus:
  src=r['content_id'];text=r['text'];lowered[src]=r['title'].lower()+' '+text.lower();seen=set();edges=[]
  for mt in PHRASE_RE.finditer(text):
   phr=mt.group(1).strip().rstrip('.,;:')
   if len(phr)<3 or phr in STOP_SINGLE or phr.lower() in JUNK:continue
   target_rows=titlemap.get(phr.lower())
   if not target_rows:continue
   ntargets=len(target_rows);targets=target_rows[:6]
   st=mt.start(1);en=st+len(phr)
   if text[st:en]!=phr:quote_bad.append({'src':src,'surface':phr,'span_start':st,'span_end':en})
   for dst,via_alias in targets:
    if dst==src or dst in seen:continue
    seen.add(dst);edges.append({'src':src,'dst':dst,'surface':phr,'span_start':st,'span_end':en,'via_alias':via_alias,'ntargets':ntargets})
  edges.sort(key=lambda e:(e['span_start'],e['span_end'],e['surface'],e['dst']))
  fwd[src]=[(e['dst'],e['surface'],e['span_start'],e['span_end']) for e in edges]
  for e in edges:
   rev.setdefault(e['dst'],[]).append(src);indeg[e['dst']]=indeg.get(e['dst'],0)+1
   edge_rows.append(e)
 for d in list(rev):rev[d].sort()
 if quote_bad:raise ValueError('quote validation failure '+json.dumps(quote_bad[:3]))
 graph={'fwd':fwd,'rev':rev,'indeg':indeg,'lowered':lowered,'edge_count':len(edge_rows),'source_count':len(fwd),'target_count':len(rev),'seconds':time.time()-t}
 Path(outdir).mkdir(parents=True,exist_ok=True)
 gp=Path(outdir)/'graph.pkl'
 with open(gp,'wb') as f:pickle.dump(graph,f,protocol=4)
 write_jsonl(Path(outdir)/'edges.jsonl',sorted(edge_rows,key=lambda e:(e['src'],e['span_start'],e['span_end'],e['surface'],e['dst'])))
 man={'schema_version':'musique-native-mention-graph-v1','native_generation':True,'hydradb_used':False,'selfgraph_used':False,'replay':False,'edge_count':len(edge_rows),'source_count':len(fwd),'target_count':len(rev),'quote_mismatches':len(quote_bad),'seconds':graph['seconds'],'graph_pickle_sha256':sha256_file(gp),'edges_jsonl_sha256':sha256_file(Path(outdir)/'edges.jsonl')}
 (Path(outdir)/'manifest.json').write_text(json.dumps(man,indent=2,sort_keys=True)+'\n')
 return graph

def augment_v5_exact(graph,qtext,base_rows,budget=24,margin=1.0,max_ins=2,slots=(8,9)):
 # Line-level transfer of pilot_v5.augment_v5 control flow, with graph object fields adapted.
 terms=set(content_terms(qtext));base=[str(d) for d,_s in base_rows]
 if not terms:return base,[],'abstain:no_terms',{'examined':0,'anchor_duplicate_consumption':0}
 top10=base[:10];texts={d:graph['lowered'].get(d) for d in top10};covs={d:cov(terms,t) for d,t in texts.items() if t};covered_any=set().union(*covs.values()) if covs else set();uncovered=terms-covered_any
 if not uncovered:return base,[],'abstain:top10_covers_all',{'examined':0,'anchor_duplicate_consumption':0}
 cand={};examined=0;dense_ids=set(base);dupconsumption=0;seen_across_anchors=set()
 for ai,aid in enumerate(top10[:5]):
  if examined>=budget:break
  targets=[(dst,'fwd',surf) for dst,surf,s,e in graph['fwd'].get(aid,[])]
  targets += [(src,'rev',None) for src in graph['rev'].get(aid,[])]
  seen_t=set()
  for tid,direction,surf in targets:
   if examined>=budget:break
   tid=str(tid)
   if tid in dense_ids or tid in seen_t:
    continue
   seen_t.add(tid);txt=graph['lowered'].get(tid)
   if txt is None:continue
   examined+=1
   if tid in seen_across_anchors:dupconsumption+=1
   seen_across_anchors.add(tid)
   tcov=cov(terms,txt);new_unc=tcov&uncovered;score=2.0*len(new_unc)+0.5*len(tcov)
   if tid not in cand or score>cand[tid][0]:cand[tid]=(score,{'target':tid,'via_anchor':aid,'direction':direction,'surface':surf,'new_terms':sorted(new_unc)})
 result=list(base);ranked=sorted(cand.values(),key=lambda x:-x[0]);qualifying=[(s,i) for s,i in ranked if len(i['new_terms'])>=1 and s>=margin]
 meta={'examined':examined,'candidates_scored':len(cand),'anchor_duplicate_consumption':dupconsumption,'uncovered_terms':sorted(uncovered)}
 if not qualifying:return base,[],'abstain:no_qualifying_bridge',meta
 ev=[];ins=0
 for s,info in qualifying:
  if ins>=max_ins or ins>=len(slots):break
  pos=slots[ins];result[pos]=info['target'];ev.append(dict(info,score=s,replaced=base[pos],position=pos));ins+=1
 return result,ev,'substituted' if ins else 'abstain:no_qualifying_bridge',meta

def evaluate_continuation(graph,qtext,base,pool,budget=24):
 terms=set(content_terms(qtext))
 if not terms:return [],{'budget_used':0},'abstain:no_terms'
 top10=base[:10];texts={d:graph['lowered'].get(d) for d in top10};covs={d:cov(terms,t) for d,t in texts.items() if t};covered_any=set().union(*covs.values()) if covs else set();uncovered=terms-covered_any
 if not uncovered:return [],{'budget_used':0},'abstain:top10_covers_all'
 cand={};examined=0;dense_ids=set(base);seen_t=set()
 for tid,_s in pool:
  if examined>=budget:break
  tid=str(tid)
  if tid in dense_ids or tid in seen_t:continue
  seen_t.add(tid);txt=graph['lowered'].get(tid)
  if txt is None:continue
  examined+=1;tcov=cov(terms,txt);new_unc=tcov&uncovered;score=2.0*len(new_unc)+0.5*len(tcov)
  if tid not in cand or score>cand[tid][0]:cand[tid]=(score,{'target':tid,'via_anchor':'continuation_pool','direction':'continuation','surface':None,'new_terms':sorted(new_unc)})
 ranked=sorted(cand.values(),key=lambda x:-x[0]);eligible=[(s,i) for s,i in ranked if len(i['new_terms'])>=1 and s>=1.0]
 return eligible,{'budget_used':examined,'candidates_scored':len(cand),'uncovered_terms':sorted(uncovered)},'ok'

def apply_graph_arms(data,graph,fusion,outdir):
 t=time.time();graph_rows=[];random_rows=[];cont_rows=[];evidence=[];rngfail=[]
 corpus=[r['content_id'] for r in data['canonical']]
 for qrow in sorted(data['queries'],key=lambda x:query_order_key(x['question'])):
  qid=qrow['id'];qtext=qrow['question'];base_rows=fusion[qid][:100];base=[d for d,_s in base_rows];scoremap={d:s for d,s in base_rows}
  rg,ev,status,meta=augment_v5_exact(graph,qtext,base_rows)
  positions=[x['position'] for x in ev]
  # Graph output.
  for rank,did in enumerate(rg[:100],1):graph_rows.append({'query_id':qid,'rank':rank,'content_id':did,'score':scoremap.get(did,0.0)})
  # Matched randomslot.
  rr=list(base);draws=[]
  if ev:
   pool=[d for d in corpus if d not in set(base)]
   seed=hashlib.sha256(('musique-randomslot-v1\0'+qtext).encode('utf8')).digest();rng=random.Random(seed)
   picks=rng.sample(pool,len(ev))
   for pick,x in zip(picks,ev):rr[x['position']]=pick;draws.append({'target':pick,'position':x['position'],'replaced':x['replaced']})
  for rank,did in enumerate(rr[:100],1):random_rows.append({'query_id':qid,'rank':rank,'content_id':did,'score':scoremap.get(did,0.0)})
  # Matched continuation control.
  pool=fusion[qid][100:1000];eligible,cmeta,cstatus=evaluate_continuation(graph,qtext,base,pool)
  rc=list(base);cev=[];deficit=0
  if ev:
   selected=eligible[:len(ev)];deficit=len(ev)-len(selected)
   for (s,info),x in zip(selected,ev):
    pos=x['position'];rc[pos]=info['target'];cev.append(dict(info,score=s,replaced=base[pos],position=pos))
  for rank,did in enumerate(rc[:100],1):cont_rows.append({'query_id':qid,'rank':rank,'content_id':did,'score':scoremap.get(did,0.0)})
  evidence.append({'query_id':qid,'graph_status':status,'graph_subs':ev,'graph_meta':meta,'randomslot_subs':draws,'continuation_subs':cev,'continuation_deficit':deficit,'continuation_meta':cmeta})
 outdir=Path(outdir);outdir.mkdir(parents=True,exist_ok=True)
 write_jsonl(outdir/'graph-slot-v5transfer.top100.jsonl',canonical_rank_rows(graph_rows,data['queries']))
 write_jsonl(outdir/'randomslot-matched.top100.jsonl',canonical_rank_rows(random_rows,data['queries']))
 write_jsonl(outdir/'continuation-matched-control.top100.jsonl',canonical_rank_rows(cont_rows,data['queries']))
 write_jsonl(outdir/'slot-evidence.jsonl',evidence)
 return {'seconds':time.time()-t,'evidence_rows':len(evidence)}

def validate_rank_universe(rows,official,depth,name,allow_short=False):
 b=by_query(rows);errors=[]
 if set(b)!={q['id'] for q in official}:errors.append(f'{name} query universe mismatch')
 for q,rs in b.items():
  if len(rs)>depth or (len(rs)!=depth and not allow_short):errors.append(f'{name} depth {len(rs)} != {depth} for {q}')
  if len({d for d,_s in rs})!=len(rs):errors.append(f'{name} duplicate content id for {q}')
  if len(errors)>4:break
 return errors

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--input-dir',required=True);ap.add_argument('--queries-jsonl',required=True);ap.add_argument('--outdir',required=True);ap.add_argument('--skip-gpu',action='store_true');a=ap.parse_args()
 out=Path(a.outdir);out.mkdir(parents=True,exist_ok=True);t0=time.time();data=load_corpus_vectors(a.input_dir)
 queries=[]
 for row in load_jsonl(a.queries_jsonl):
  if set(row)!={'query_id','question'}:raise ValueError('inference query rows must contain exactly query_id/question')
  queries.append({'id':row['query_id'],'question':row['question']})
 if len(queries)!=NQUERIES:raise ValueError(f'inference query count {len(queries)} != {NQUERIES}')
 if sha256_file(a.queries_jsonl)!='30f0e94c137615fb6440b3d301b9530f3944babf441d56b6b60fa300b89c690c':raise ValueError('inference query file hash mismatch')
 data['queries']=queries;data['receipt']['queries_sha256']=sha256_file(a.queries_jsonl);data['receipt']['queries_rows']=len(queries)
 (out/'input-validation.json').write_text(json.dumps(data['receipt'],indent=2,sort_keys=True)+'\n')
 # Dense + GPU parity receipt.
 dense_rows,dense_seconds=dense_retrieve(data,out/'dense-bgem3-flatip-d1000.top1000.jsonl',1000,None if a.skip_gpu else out/'gpu-parity.json')
 # Lexical.
 lex_rows,boundary,lex_seconds=lexical_retrieve(data,out/'bm25-index',out/'lexical-bm25-d1000.top1000.jsonl',1000)
 dense=by_query(dense_rows);lex=by_query(lex_rows)
 norm=fuse_normsum(dense,lex,.75,1000);rrf=fuse_rrf(dense,lex,60,1000)
 write_jsonl(out/'fusion-normsum-d1000-a075.top1000.jsonl',rows_from_mapping(norm,queries,1000))
 write_jsonl(out/'fusion-rrf-d1000-k60-w1-w1.top1000.jsonl',rows_from_mapping(rrf,queries,1000))
 random_rows=random_retrieve(data,out/'random-d1000.top1000.jsonl',1000)
 graph=build_graph(data,out/'graph')
 slotmeta=apply_graph_arms(data,graph,norm,out)
 errors=[]
 for name,path,depth in [
  ('dense','dense-bgem3-flatip-d1000.top1000.jsonl',1000),('lexical','lexical-bm25-d1000.top1000.jsonl',1000),('normsum','fusion-normsum-d1000-a075.top1000.jsonl',1000),('rrf','fusion-rrf-d1000-k60-w1-w1.top1000.jsonl',1000),('random','random-d1000.top1000.jsonl',1000),
  ('graph','graph-slot-v5transfer.top100.jsonl',100),('randomslot','randomslot-matched.top100.jsonl',100),('continuation','continuation-matched-control.top100.jsonl',100)]:
  rr=load_jsonl(out/path);errors.extend(validate_rank_universe(rr,queries,depth,name,allow_short=(name=='lexical')))
 shallow_lexical=sum(1 for x in load_jsonl(out/'lexical-bm25-d1000.top1000.jsonl.boundary.jsonl') if x['matched_rows']<1000)
 man={'schema_version':'musique-retrieval-run-v1','valid':not errors,'errors':errors,'shallow_lexical_queries':shallow_lexical,'depth_semantics':'1000 is a maximum; lexical rows may be shallower when the disjunctive matched set is exhausted, as predeclared','seconds':time.time()-t0,'dense_seconds':dense_seconds,'lexical_seconds':lex_seconds,'slot_seconds':slotmeta['seconds'],'test_access':'none','gold_read':False,'ranking_files':{}}
 for p in sorted(out.glob('*.jsonl')):
  if p.name.endswith('.boundary.jsonl') or p.name=='slot-evidence.jsonl' or p.name.startswith(('dense-','lexical-','fusion-','random-','graph-','continuation-')):man['ranking_files'][p.name]=sha256_file(p)
 man['script_sha256']=sha256_file(__file__);man['common_sha256']=sha256_file(Path(__file__).with_name('musique_common.py'))
 (out/'run-manifest.json').write_text(json.dumps(man,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'valid':not errors,'errors':errors,'seconds':man['seconds'],'manifest_sha256':sha256_file(out/'run-manifest.json')},sort_keys=True))
 raise SystemExit(1 if errors else 0)
if __name__=='__main__':main()
