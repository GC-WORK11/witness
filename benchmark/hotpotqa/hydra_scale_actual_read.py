#!/usr/bin/env python3
"""Full-dev bounded-24 frozen intervention comparison using actual HydraDB graph reads.

Order provenance contract mention-order-v1: every MENTIONS edge carries explicit
fwd_order_key (position in the source outgoing mention stream) and rev_order_key
(position in the target incoming mention stream). The legacy frozen pickle did not
persist these as standalone fields, so this migration recovers them from its list
positions; new writers should emit the same keys at edge-write time.
"""
import asyncio,json,time,sys,os,hashlib,collections,argparse
from pilot_v5 import augment_v5
from selfgraph.stores.hydradb import HydraDBStore
from selfgraph._serde import L_ENTITY,encode_entity_props,encode_relation_props
from selfgraph.ids import entity_id,relation_id
from datetime import datetime,timezone

NS='hpqa-alpha075d1k-order-v1'
BATCH=500
LIMIT=1000
READ_BATCH=50

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def strip_nulls(p):return {k:v for k,v in p.items() if v is not None}
def dumpj(obj,p):open(p,'w').write(json.dumps(obj,indent=2,sort_keys=True,default=str)+'\n')
def write_jsonl(path,rows):
 with open(path,'w') as w:
  for r in rows:w.write(json.dumps(r,sort_keys=True,separators=(',',':'))+'\n')

async def ingest(store,docs,edgeinfo):
 created=datetime.now(timezone.utc);t0=time.perf_counter();errors=[]
 dl=sorted(docs)
 for i in range(0,len(dl),BATCH):
  rows=[]
  for did in dl[i:i+BATCH]:
   eid=entity_id('Doc',did)
   rows.append((eid,strip_nulls(encode_entity_props(ns=NS,id=eid,type='Doc',name=did,aliases=[],external_ids={},properties={'did':did},source_count=1,created_at=created,updated_at=created))))
  try:
   async with store.transaction():await store.upsert_new_nodes(NS,L_ENTITY,rows,extra_label='Doc')
  except Exception as e:errors.append({'stage':'nodes','batch':i,'error':str(e)[:500]})
  if (i//BATCH)%5==0:print('nodes batch',i//BATCH+1,'of',(len(dl)+BATCH-1)//BATCH,flush=True)
 edge_rows=[];seen_relation=set();relation_dedup=0;order_bad=[]
 for key in sorted(edgeinfo):
  x=edgeinfo[key];fa=entity_id('Doc',x['src']);fb=entity_id('Doc',x['dst']);rid=relation_id(fa,'MENTIONS',fb)
  if rid in seen_relation:relation_dedup+=1;continue
  seen_relation.add(rid)
  if not isinstance(x.get('fwd_order_key'),int) or not isinstance(x.get('rev_order_key'),int):
   order_bad.append({'edge':key,'fwd_order_key':x.get('fwd_order_key'),'rev_order_key':x.get('rev_order_key')})
  props=strip_nulls(encode_relation_props(ns=NS,id=rid,revision=1,properties={
   'did_src':x['src'],'did_dst':x['dst'],'surface':x['surface'],'span_start':x['span_start'],'span_end':x['span_end'],
   'order_schema':'mention-order-v1','fwd_order_key':x['fwd_order_key'],'rev_order_key':x['rev_order_key'],
   'fwd_order_basis':'outgoing_mention_stream_position','rev_order_basis':'incoming_mention_stream_position',
   'legacy_order_recovery':'edges2-adj-pickle-list-position'
  },event_time=None,created_at=created,is_current=True,source_count=1))
  edge_rows.append(('MENTIONS',fa,fb,props))
 if order_bad:errors.append({'stage':'order-key-validation','count':len(order_bad),'first10':order_bad[:10]})
 for i in range(0,len(edge_rows),BATCH):
  try:
   async with store.transaction():await store.create_edges(NS,L_ENTITY,L_ENTITY,edge_rows[i:i+BATCH])
  except Exception as e:errors.append({'stage':'edges','batch':i,'error':str(e)[:500]})
  if (i//BATCH)%5==0:print('edges batch',i//BATCH+1,'of',(len(edge_rows)+BATCH-1)//BATCH,flush=True)
 return {'seconds':time.perf_counter()-t0,'errors':errors,'node_rows':len(dl),'edge_rows':len(edge_rows),'relation_dedup':relation_dedup}

async def match_all(store,*,anchor_eids,direction):
 rows=[];skip=0
 while True:
  kw={'from_label':L_ENTITY,'to_label':L_ENTITY,'type':'MENTIONS','current_only':True,'skip':skip,'limit':LIMIT}
  if direction=='out':kw['from_in']=anchor_eids
  else:kw['to_in']=anchor_eids
  batch=await store.match_edges(NS,**kw)
  rows.extend(batch)
  if len(batch)<LIMIT:break
  skip+=len(batch)
 return rows

async def prefetch(store,anchors,docs,edgeinfo):
 eid2did={entity_id('Doc',d):d for d in docs}
 expected_out={a:set() for a in anchors};expected_in={a:set() for a in anchors}
 for (src,dst),x in edgeinfo.items():
  fa=entity_id('Doc',src);fb=entity_id('Doc',dst)
  if src in expected_out:expected_out[src].add((fa,fb))
  if dst in expected_in:expected_in[dst].add((fa,fb))
 result={};verify=[];anchor_list=sorted(anchors)
 for bi in range(0,len(anchor_list),READ_BATCH):
  chunk=anchor_list[bi:bi+READ_BATCH];eids=[entity_id('Doc',a) for a in chunk];eidmap={entity_id('Doc',a):a for a in chunk}
  outrows=inrows=[];attempts=0;err=None
  for attempt in range(6):
   attempts=attempt+1
   try:
    outrows=await match_all(store,anchor_eids=eids,direction='out')
    inrows=await match_all(store,anchor_eids=eids,direction='in')
    err=None
   except Exception as e:
    err=str(e)[:300];outrows=inrows=[]
   gotout={a:set() for a in chunk};gotin={a:set() for a in chunk}
   for r in outrows:
    a=eidmap.get(r['from_id'])
    if a is not None:gotout[a].add((r['from_id'],r['to_id']))
   for r in inrows:
    a=eidmap.get(r['to_id'])
    if a is not None:gotin[a].add((r['from_id'],r['to_id']))
   if err is None and all(gotout[a]==expected_out[a] and gotin[a]==expected_in[a] for a in chunk):break
   await asyncio.sleep(min(0.5*(2**attempt),8.0))
  for a in chunk:
   fa=entity_id('Doc',a)
   result[a]=([r for r in outrows if r['from_id']==fa],[r for r in inrows if r['to_id']==fa])
   verify.append({'anchor':a,'ok':err is None and {(r['from_id'],r['to_id']) for r in result[a][0]}==expected_out[a] and {(r['from_id'],r['to_id']) for r in result[a][1]}==expected_in[a],
    'attempts':attempts,'expected_out':len(expected_out[a]),'got_out':len({(r['from_id'],r['to_id']) for r in result[a][0]}),'expected_in':len(expected_in[a]),'got_in':len({(r['from_id'],r['to_id']) for r in result[a][1]}),'last_error':err})
  print('prefetch batch',bi//READ_BATCH+1,'of',(len(anchor_list)+READ_BATCH-1)//READ_BATCH,'attempts',attempts,flush=True)
 return result,verify,eid2did

def parse_meta(row):
 try:return json.loads(row.get('props',{}).get('properties_json') or '{}')
 except Exception:return {}

def build_hv4(v4,prefetched,eid2did):
 fwd={};rev={};ord_missing=[];ord_duplicates=[];schema_bad=[]
 for aid,(out,inn) in prefetched.items():
  fr=[];seenf=set()
  for r in out:
   m=parse_meta(r);did=eid2did.get(r['to_id'])
   if did is None:continue
   key=m.get('fwd_order_key')
   if key is None:ord_missing.append({'anchor':aid,'direction':'out','to':did})
   elif key in seenf:ord_duplicates.append({'anchor':aid,'direction':'out','key':key,'to':did})
   else:seenf.add(key)
   if m.get('order_schema')!='mention-order-v1':schema_bad.append({'anchor':aid,'direction':'out','to':did,'schema':m.get('order_schema')})
   fr.append((key if key is not None else 10**18,did,m.get('surface'),m.get('span_start'),m.get('span_end')))
  bk=[];seenb=set()
  for r in inn:
   m=parse_meta(r);did=eid2did.get(r['from_id'])
   if did is None:continue
   key=m.get('rev_order_key')
   if key is None:ord_missing.append({'anchor':aid,'direction':'in','from':did})
   elif key in seenb:ord_duplicates.append({'anchor':aid,'direction':'in','key':key,'from':did})
   else:seenb.add(key)
   if m.get('order_schema')!='mention-order-v1':schema_bad.append({'anchor':aid,'direction':'in','from':did,'schema':m.get('order_schema')})
   bk.append((key if key is not None else 10**18,did))
  fr.sort(key=lambda x:(x[0],x[1]));bk.sort(key=lambda x:(x[0],x[1]))
  fwd[aid]=[(did,surf,s,e) for key,did,surf,s,e in fr]
  rev[aid]=[did for key,did in bk]
 class HV4:
  def __init__(self,base):
   self.fwd=fwd;self.rev=rev;self._v4=base;self._shuffle_map=None
  def fetch(self,d):return self._v4.fetch(d)
 return HV4(v4),{'missing':ord_missing,'duplicates':ord_duplicates,'schema_bad':schema_bad}

def compare_queries(v4,hv4,queries,cands,qids,out_prefix):
 parity=[];mismatches=[];evidence=[]
 raw_path=f'{out_prefix}-rankings-raw.jsonl';rc_path=f'{out_prefix}-rankings-rankconsistent.jsonl'
 same=same_ev=same_status=0
 with open(raw_path,'w') as raw,open(rc_path,'w') as rc:
  for n,qid in enumerate(sorted(qids)):
   dense_rows=cands[qid]
   rg_mem,ev_mem,st_mem=augment_v5(v4,queries[qid],dense_rows,mode='graph')
   rg_db,ev_db,st_db=augment_v5(hv4,queries[qid],dense_rows,mode='graph')
   eq=rg_mem==rg_db;eeq=ev_mem==ev_db;seq=st_mem==st_db
   same+=eq;same_ev+=eeq;same_status+=seq
   rec={'query_id':qid,'ranking_equal':eq,'evidence_equal':eeq,'status_equal':seq,'proxy_status':st_mem,'hydra_status':st_db,
        'proxy_targets':[x['target'] for x in ev_mem],'hydra_targets':[x['target'] for x in ev_db]}
   if not eq:rec['proxy_top15']=rg_mem[:15];rec['hydra_top15']=rg_db[:15]
   if not eeq:rec['proxy_evidence']=ev_mem;rec['hydra_evidence']=ev_db
   parity.append(rec)
   if not (eq and eeq and seq):mismatches.append(rec)
   evidence.append({'query_id':qid,'status':st_db,'subs':ev_db[:3]})
   scoremap={str(d):s for d,s in dense_rows}
   for rank,did in enumerate(rg_db[:100],1):
    raw.write(json.dumps({'query_id':qid,'rank':rank,'doc_id':did,'score':scoremap.get(str(did),0.0)},separators=(',',':'))+'\n')
    rc.write(json.dumps({'query_id':qid,'rank':rank,'doc_id':did,'score':float(1001-rank)},separators=(',',':'))+'\n')
   if (n+1)%1000==0:print('compared',n+1,flush=True)
 paths={'parity':f'{out_prefix}-parity.jsonl','mismatches':f'{out_prefix}-mismatch-log.jsonl','evidence':f'{out_prefix}-evidence.jsonl','raw_rankings':raw_path,'rankconsistent_rankings':rc_path}
 write_jsonl(paths['parity'],parity);write_jsonl(paths['mismatches'],mismatches);write_jsonl(paths['evidence'],evidence)
 return {'queries':len(qids),'same_rankings':same,'same_evidence':same_ev,'same_status':same_status,'mismatches':len(mismatches),'paths':paths,
         'sha256':{k:shafile(p) for k,p in paths.items()}}

