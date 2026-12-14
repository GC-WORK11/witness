#!/usr/bin/env python3
"""Independent post-generation audit of every mention edge against pinned parquet rows."""
import argparse,json,pickle,os,time,hashlib
import multiprocessing as mp
import pyarrow.parquet as pq

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
_TM=None
def initw(tm):
 global _TM;_TM=tm

def task_audit(args):
 t,outdir=args;si=t['shard'];rgi=t['row_group'];g0=t['global_start']
 tab=pq.ParquetFile(t['shard_path']).read_row_group(rgi,columns=['_id','title','text'])
 ids=tab.column('_id').to_pylist();titles=tab.column('title').to_pylist();texts=tab.column('text').to_pylist()
 pos={str(x):i for i,x in enumerate(ids)}
 stem=f's{si:02d}-rg{rgi:04d}'
 rows=pickle.load(open(os.path.join(outdir,'edges',stem+'.edges.pkl'),'rb'))
 bad=[];seen_pairs=set();fwnext={};n=0
 for row in rows:
  n+=1
  if len(row)!=11:bad.append({'error':'schema','row':row});continue
  src,dst,surf,s,e,va,nt,src_ord,fwk,corder,ttitle=row
  i=pos.get(src)
  if i is None:bad.append({'error':'src_missing','src':src});continue
  if src_ord!=g0+i:bad.append({'error':'src_ord_mismatch','src':src,'expected':g0+i,'actual':src_ord})
  text=texts[i]
  if not (0<=s<=e<=len(text)) or text[s:e]!=surf:bad.append({'error':'quote_span_mismatch','src':src,'dst':dst,'surface':surf,'span_start':s,'span_end':e})
  if (src,dst) in seen_pairs:bad.append({'error':'duplicate_src_dst','src':src,'dst':dst})
  seen_pairs.add((src,dst))
  expfw=fwnext.get(src,0)
  if fwk!=expfw:bad.append({'error':'fwk_mismatch','src':src,'expected':expfw,'actual':fwk})
  fwnext[src]=expfw+1
  rows_tm=_TM.get(surf.lower())
  if not rows_tm:bad.append({'error':'surface_missing_title_map','src':src,'surface':surf});continue
  if len({x[0] for x in rows_tm})!=nt:bad.append({'error':'ntargets_mismatch','src':src,'surface':surf,'expected':len({x[0] for x in rows_tm}),'actual':nt})
  if corder>=min(6,len(rows_tm)):bad.append({'error':'candidate_order_outside_first6','src':src,'surface':surf,'candidate_order':corder})
  else:
   exp=rows_tm[corder]
   if exp!=(dst,ttitle,va):bad.append({'error':'target_title_map_row_mismatch','src':src,'surface':surf,'candidate_order':corder,'expected':exp,'actual':(dst,ttitle,va)})
  if len(bad)>20:break
 return {'part':stem,'edges':n,'bad_count':len(bad),'bad_first3':bad[:3]}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',default='benchmark/benchmark-out/hotpotqa/independent');ap.add_argument('--workers',type=int,default=16);a=ap.parse_args()
 t0=time.perf_counter();tasks=pickle.load(open(os.path.join(a.out,'tasks.pkl'),'rb'))
 tm=pickle.load(open(os.path.join(a.out,'canonical-title-map.pkl'),'rb'))['title_map']
 ctx=mp.get_context('fork');total=badtot=0;done=0;badparts=[]
 with ctx.Pool(a.workers,initializer=initw,initargs=(tm,)) as pool:
  for st in pool.imap_unordered(task_audit,[(t,a.out) for t in tasks],chunksize=1):
   done+=1;total+=st['edges'];badtot+=st['bad_count']
   if st['bad_count']:badparts.append(st)
   if done%100==0:print('audit',done,'edges',total,'bad',badtot,flush=True)
 res={'schema_version':'ic006-hotpotqa-independent-edge-quote-audit-v1','seconds':time.perf_counter()-t0,'row_groups':done,'edges_audited':total,'bad_count':badtot,'bad_parts_first10':badparts[:10],'valid':badtot==0,'audit_script_sha256':shafile(__file__)}
 p=os.path.join(a.out,'independent-edge-quote-audit.json');open(p,'w').write(json.dumps(res,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'edges_audited':total,'bad_count':badtot,'valid':badtot==0,'audit_sha256':shafile(p),'seconds':res['seconds']},indent=2,sort_keys=True))
if __name__=='__main__':main()
