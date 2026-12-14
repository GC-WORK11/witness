#!/usr/bin/env python3
"""Plan the minimal sufficient bounded-24 mention subgraph for full-dev actual-read parity."""
import json,collections,time,pickle,hashlib,os
from pilot import content_terms
from pilot_v4 import cov

def scan_plan(v4,queries,cands,budget=24):
 req_refs=set();anchors=set();qm={};scanning_queries=[]
 histograms=collections.Counter();access_count=0;examined_total=0
 t0=time.perf_counter()
 for n,qid in enumerate(sorted(cands)):
  dense_rows=cands[qid]
  terms=set(content_terms(queries[qid]))
  base=[str(d) for d,_ in dense_rows]
  if not terms:
   qm[qid]={'scan':False,'reason':'no_terms'};continue
  top10=base[:10]
  texts={d:v4.fetch(d) for d in top10}
  covs={d:cov(terms,t) for d,t in texts.items() if t}
  covered_any=set().union(*covs.values()) if covs else set()
  uncovered=terms-covered_any
  if not uncovered:
   qm[qid]={'scan':False,'reason':'top10_covers_all'};continue
  examined=0;accessed=0;dense_ids=set(base);touched=[]
  for aid in top10[:5]:
   if examined>=budget:break
   touched.append(aid);anchors.add(aid)
   fl=v4.fwd.get(aid,[]);rl=v4.rev.get(aid,[])
   def iter_targets():
    for i,x in enumerate(fl):yield ('fwd',i,x)
    for i,x in enumerate(rl):yield ('rev',i,x)
   seen_t=set()
   for kind,i,item in iter_targets():
    if examined>=budget:break
    accessed+=1
    if kind=='fwd':
     dst=str(item[0]);tid=dst;edge=(aid,dst)
    else:
     src=str(item);tid=src;edge=(src,aid)
    req_refs.add(edge)
    if tid in dense_ids or tid in seen_t:continue
    seen_t.add(tid)
    txt=v4.fetch(tid)
    if txt is None:continue
    examined+=1
  access_count+=accessed;examined_total+=examined
  histograms[examined]+=1
  scanning_queries.append(qid)
  qm[qid]={'scan':True,'anchors_touched':touched,'edge_rows_accessed':accessed,'examined':examined}
  if (n+1)%1000==0:print('planned',n+1,'elapsed',round(time.perf_counter()-t0,1),flush=True)
 return req_refs,anchors,qm,scanning_queries,histograms,access_count,examined_total

def enrich_edges(v4,req_refs):
 edgeinfo={};missing=[];fwdpos_cache={};revpos_cache={}
 t0=time.perf_counter()
 for n,(src,dst) in enumerate(sorted(req_refs)):
  if src not in fwdpos_cache:
   fwdpos_cache[src]={str(x[0]):(i,x) for i,x in enumerate(v4.fwd.get(src,[]))}
  fm=fwdpos_cache[src].get(dst)
  if fm is None:
   missing.append({'edge':[src,dst],'missing':'forward_metadata'});continue
  fi,(fdst,surf,s,e)=fm
  if dst not in revpos_cache:
   revpos_cache[dst]={str(x):i for i,x in enumerate(v4.rev.get(dst,[]))}
  ri=revpos_cache[dst].get(src)
  if ri is None:
   missing.append({'edge':[src,dst],'missing':'reverse_position'});continue
  edgeinfo[(src,dst)]={'src':src,'dst':dst,'surface':surf,'span_start':s,'span_end':e,'fwd_order_key':fi,'rev_order_key':ri}
  if (n+1)%100000==0:print('enriched',n+1,'elapsed',round(time.perf_counter()-t0,1),flush=True)
 return edgeinfo,missing

