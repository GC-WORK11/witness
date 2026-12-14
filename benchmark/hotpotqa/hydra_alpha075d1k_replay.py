#!/usr/bin/env python3
"""alpha075-depth1000 full-dev actual HydraDB/SelfGraph replay for the independent graph lane.

Parameterized from hydra_scale_v6_replay.py; dev only, no qrels in generation.
"""
import asyncio,json,time,sys,os,hashlib,collections,argparse,pickle
import zstandard as zstd
from plan_hydra_scale import scan_plan
import hydra_scale_actual_read as hsa
from selfgraph.stores.hydradb import HydraDBStore

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def dumpj(obj,p):open(p,'w').write(json.dumps(obj,indent=2,sort_keys=True,default=str)+'\n')
def load_queries(path):
 q={}
 for line in open(path,encoding='utf8'):
  r=json.loads(line);q[str(r['query_id'])]=r['text']
 return q
def load_ranking(path):
 c=collections.defaultdict(list)
 for line in open(path):
  r=json.loads(line);c[str(r['query_id'])].append((int(r['rank']),str(r['doc_id']),float(r['score'])))
 out={}
 for q,rows in c.items():
  rows.sort()
  if len(rows)!=100 or [x[0] for x in rows]!=list(range(1,101)):raise ValueError(f'noncanonical top100 rows for {q}')
  out[q]=[(d,s) for rank,d,s in rows]
 return out
class IndependentV4:
 def __init__(self,graph_path,corpus_path):
  e=pickle.load(open(graph_path,'rb'))
  self.fwd,self.rev,self.indeg=e['fwd'],e['rev'],e['indeg']
  self.corpus=pickle.load(open(corpus_path,'rb'))
  self._shuffle_map=None
 def fetch(self,did):return self.corpus.get(str(did))

def load_edgeinfo_explicit(path,req_refs):
 need=set(req_refs);found={};missing_meta=[];t0=time.perf_counter();n=0
 with open(path,'rb') as raw,zstd.ZstdDecompressor().stream_reader(raw) as zr:
  import io
  for line in io.TextIOWrapper(zr,encoding='utf8'):
   n+=1
   # compact schema: s,d,q,a,b,v,n,o,f,r,c,t
   r=json.loads(line);key=(r['s'],r['d'])
   if key in need:
    found[key]={'src':r['s'],'dst':r['d'],'surface':r['q'],'span_start':r['a'],'span_end':r['b'],'fwd_order_key':r['f'],'rev_order_key':r['r']}
   if n%5000000==0:print('edgeinfo scanned',n,'found',len(found),'of',len(need),flush=True)
   if len(found)==len(need):break
 for key in sorted(need-set(found)):
  missing_meta.append({'edge':list(key),'missing':'explicit_edgeinfo_row'})
 return found,missing_meta,{'rows_scanned':n,'seconds':time.perf_counter()-t0,'explicit_rows_found':len(found)}

def semantic_evidence_compare(actual_path,reference_path):
 def load(p):
  out={}
  for line in open(p):
   r=json.loads(line);out[r['query_id']]={'status':r['status'],'subs':r.get('subs',[])[:3]}
  return out
 a=load(actual_path);b=load(reference_path);bad=[]
 if set(a)!=set(b):return {'ok':False,'error':'query universe mismatch','actual_queries':len(a),'reference_queries':len(b)}
 for q in sorted(a):
  if a[q]!=b[q]:bad.append({'query_id':q,'actual':a[q],'reference':b[q]})
 return {'ok':not bad,'mismatch_count':len(bad),'first20':bad[:20],'queries':len(a)}

async def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--namespace',required=True);ap.add_argument('--outprefix',required=True);ap.add_argument('--skip-ingest',action='store_true')
 ap.add_argument('--input-ranking',required=True);ap.add_argument('--reference-evidence',required=True);ap.add_argument('--expected-rank-sha',required=True)
 ap.add_argument('--graph-adj',required=True);ap.add_argument('--graph-corpus',required=True);ap.add_argument('--edgeinfo',required=True)
 ap.add_argument('--query-order',required=True);ap.add_argument('--sample-qids',required=True);ap.add_argument('--token-path',required=True)
 ap.add_argument('--bolt-url',required=True)
 args=ap.parse_args()
 t0=time.perf_counter();print('loading inputs independent',flush=True)
 queries=load_queries(args.query_order);input_path=args.input_ranking;cands=load_ranking(input_path)
 gp=args.graph_adj;cp=args.graph_corpus;v4=IndependentV4(gp,cp)
 graph_desc={'type':'independent no-qrels generated graph/corpus','graph_sha256':shafile(gp),'corpus_sha256':shafile(cp),'order_key_source':'independent generation: explicit fwd/rev keys read from generated edgeinfo artifact'}
 expected_rank_sha=args.expected_rank_sha;reference_evidence=args.reference_evidence
 print('planning bounded-24 v6 fusion subgraph',flush=True)
 req_refs,anchors,qm,scanning_queries,histograms,access_count,examined_total=scan_plan(v4,queries,cands)
 edgeinfo,missing,edge_scan=load_edgeinfo_explicit(args.edgeinfo,req_refs)
 docs=set(anchors)
 for s,d in edgeinfo:docs.add(s);docs.add(d)
 print('subgraph anchors',len(anchors),'docs',len(docs),'edges',len(edgeinfo),'missing_meta',len(missing),flush=True)
 if missing:raise RuntimeError('missing edge metadata; refusing ambiguous ingest')
 hsa.NS=args.namespace
 token=open(args.token_path).read().strip();store=HydraDBStore(args.bolt_url,auth=('neo4j',token),database='default')
 if args.skip_ingest:ingest_stats={'seconds':0.0,'errors':[],'node_rows':len(docs),'edge_rows':len(edgeinfo),'relation_dedup':0,'skipped':True}
 else:ingest_stats=await hsa.ingest(store,docs,edgeinfo)
 print('ingest complete',json.dumps(ingest_stats),flush=True)
 if ingest_stats['errors']:raise RuntimeError('ingest errors; refusing comparison')
 prefetched,verify,eid2did=await hsa.prefetch(store,anchors,docs,edgeinfo)
 badverify=[x for x in verify if not x['ok']]
 print('endpoint verification bad',len(badverify),flush=True)
 if badverify:raise RuntimeError('endpoint verification failures; refusing comparison')
 hv4,ordstat=hsa.build_hv4(v4,prefetched,eid2did)
 print('order validation',json.dumps({k:len(v) for k,v in ordstat.items()}),flush=True)
 if any(ordstat.values()):raise RuntimeError('explicit order provenance invalid; refusing comparison')
 sample=json.load(open(args.sample_qids))
 sample_stats=hsa.compare_queries(v4,hv4,queries,cands,sample,f'{args.outprefix}-sample150')
 print('sample150 parity',json.dumps({k:v for k,v in sample_stats.items() if k!='paths' and k!='sha256'}),flush=True)
 if sample_stats['mismatches']:raise SystemExit(3)
 full_stats=hsa.compare_queries(v4,hv4,queries,cands,sorted(cands),f'{args.outprefix}-full')
 actual_rank_sha=full_stats['sha256']['rankconsistent_rankings'];rank_pinned_exact=(actual_rank_sha==expected_rank_sha)
 evidence_check=semantic_evidence_compare(full_stats['paths']['evidence'],reference_evidence)
 print('pinned comparison',json.dumps({'rank_sha_exact':rank_pinned_exact,'actual_rank_sha':actual_rank_sha,'expected_rank_sha':expected_rank_sha,'evidence_ok':evidence_check['ok'],'evidence_mismatch_count':evidence_check.get('mismatch_count')}),flush=True)
 manifest={
  'schema_version':'childd-hydra-v6-fusion-order-scale-v1','lane':'independent','namespace':args.namespace,'seconds_total':time.perf_counter()-t0,
  'order_contract':'mention-order-v1 explicit fwd_order_key/rev_order_key on every edge',
  'input':{'path':input_path,'sha256':shafile(input_path),'description':'alpha075 depth-1000 dev top100 baseline input for this replay; exact path/hash govern'},
  'graph':graph_desc,'edge_scan':edge_scan,
  'queries_total':len(cands),'queries_scanning':len(scanning_queries),'queries_not_scanning':len(cands)-len(scanning_queries),
  'anchors':len(anchors),'docs':len(docs),'unique_directed_edges':len(edgeinfo),'edge_rows_accessed_sum_over_queries':access_count,'examined_candidates_sum_over_queries':examined_total,
  'ingest':ingest_stats,'endpoint_verification':{'anchors':len(verify),'bad':len(badverify),'max_attempts':max(x['attempts'] for x in verify)},
  'order_validation_counts':{k:len(v) for k,v in ordstat.items()},
  'sample150':{k:v for k,v in sample_stats.items() if k in ('queries','same_rankings','same_evidence','same_status','mismatches','sha256')},
  'full':{k:v for k,v in full_stats.items() if k in ('queries','same_rankings','same_evidence','same_status','mismatches','sha256')},
  'pinned_reference':{'expected_rankconsistent_sha256':expected_rank_sha,'actual_rankconsistent_sha256':actual_rank_sha,'rankconsistent_sha_exact':rank_pinned_exact,'evidence_semantic_check':evidence_check,'reference_evidence_sha256':shafile(reference_evidence)},
  'limitations':['graph adjacency is actual HydraDB readback through exact SelfGraph serialization; corpus lowered text remains a local artifact used by fetch()','minimal sufficient bounded-24 edge prefix union is ingested, not the full corpus mention graph','edge existence verified by endpoint scans, not edge-id equality'],
 }
 dumpj(manifest,f'{args.outprefix}-manifest.json')
 print('V6-REPLAY-DONE',json.dumps({'lane':'independent','sample150':manifest['sample150'],'full':manifest['full'],'pinned_reference':{'rankconsistent_sha_exact':rank_pinned_exact,'evidence_ok':evidence_check['ok']}},sort_keys=True),flush=True)
 if not rank_pinned_exact or not evidence_check['ok'] or full_stats['mismatches']:
  raise SystemExit(4)
if __name__=='__main__':asyncio.run(main())
