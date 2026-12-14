#!/usr/bin/env python3
"""Build pre-registered matched-slot sensitivity rankings for graph/deepcontrol pairs."""
import json,collections,hashlib,time,os

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def load_baseline(path):
 out={}
 rows=collections.defaultdict(list)
 for line in open(path):
  r=json.loads(line);rows[str(r['query_id'])].append((int(r['rank']),str(r['doc_id'])))
 for_debug=0
 for q,rs in rows.items():
  rs.sort()
  if len(rs)!=100 or [x[0] for x in rs]!=list(range(1,101)):raise ValueError('noncanonical baseline '+q)
  out[q]=[d for _,d in rs]
 return out
def load_evidence(path):
 out={}
 for line in open(path):
  r=json.loads(line);out[str(r['query_id'])]=r
 return out
def subs_sorted(ev):
 return sorted(ev.get('subs',[]),key=lambda x:x['position'])
def build_pair(label,baseline,gev,cev,outdir):
 ledger=[];outputs={}
 for arm,ev in [('graph',gev),('deepcontrol',cev)]:
  path=os.path.join(outdir,f'sensitivity-{label}-{arm}-matchedslot.rankconsistent.jsonl')
  outputs[arm]=path
  with open(path,'w') as w:
   for q in sorted(baseline):
    e=ev[q];subs=subs_sorted(e)
    # n_match is written by outer loop into ledger; recompute identically here.
    other=cev if arm=='graph' else gev
    nmatch=min(len(subs_sorted(e)),len(subs_sorted(other[q])))
    ranking=list(baseline[q])
    for sub in subs[:nmatch]:
     pos=sub['position']
     if pos not in (8,9):raise ValueError(f'bad position {pos} {q}')
     if ranking[pos]!=sub['replaced']:raise ValueError(f'replaced mismatch {q} pos{pos}')
     ranking[pos]=sub['target']
    for rank,d in enumerate(ranking,1):
     w.write(json.dumps({'query_id':q,'rank':rank,'doc_id':d,'score':float(1001-rank)},separators=(',',':'))+'\n')
 counts=collections.Counter();positions=collections.Counter();truncated=collections.Counter()
 with open(os.path.join(outdir,f'sensitivity-{label}-matchedslot-ledger.jsonl'),'w') as w:
  for q in sorted(baseline):
   gs=subs_sorted(gev[q]);cs=subs_sorted(cev[q]);nmatch=min(len(gs),len(cs))
   applied=[] if nmatch==0 else ([8] if nmatch==1 else [8,9])
   rec={'query_id':q,'graph_substitutions':len(gs),'control_substitutions':len(cs),'matched_substitutions':nmatch,'positions_applied_zero_based':applied,'graph_truncated_substitutions':len(gs)-nmatch,'control_truncated_substitutions':len(cs)-nmatch,'graph_status':gev[q]['status'],'control_status':cev[q]['status'],'control_required_substitutions':cev[q].get('required_substitutions'),'control_inserted_substitutions':cev[q].get('inserted_substitutions')}
   w.write(json.dumps(rec,sort_keys=True,separators=(',',':'))+'\n')
   ledger.append(rec);counts[(len(gs),len(cs),nmatch)]+=1;positions[str(tuple(applied))]+=1
   if rec['graph_truncated_substitutions']:truncated['graph']+=1
   if rec['control_truncated_substitutions']:truncated['control']+=1
 return outputs,os.path.join(outdir,f'sensitivity-{label}-matchedslot-ledger.jsonl'),{'queries':len(ledger),'substitution_count_triplets_graph_control_matched':{str(k):v for k,v in sorted(counts.items())},'positions_applied_counts':dict(positions),'queries_with_truncated_graph_substitutions':truncated['graph'],'queries_with_truncated_control_substitutions':truncated['control']}

def main():
 import argparse
 ap=argparse.ArgumentParser()
 ap.add_argument('--baseline',required=True)
 ap.add_argument('--graph-evidence',required=True)
 ap.add_argument('--control-evidence',required=True)
 ap.add_argument('--label',default='independent')
 ap.add_argument('--outdir',required=True)
 a=ap.parse_args()
 os.makedirs(a.outdir,exist_ok=True)
 baseline=load_baseline(a.baseline)
 specs=[(a.label,load_evidence(a.graph_evidence),load_evidence(a.control_evidence))]
 cfg={'schema_version':'ic006-hotpotqa-matched-slot-sensitivity-v1','created_epoch':time.time(),'protocol':'For each query apply first min(len(graph.subs),len(control.subs)) substitutions in both arms at the same zero-based replacement positions; zero means unchanged baseline. Positions are prefix ordered 8 then 9. Primary arms unchanged.','baseline_sha256':shafile(a.baseline),'pairs':{},'outputs':{}}
 for label,gev,cev in specs:
  if set(gev)!=set(baseline) or set(cev)!=set(baseline):raise ValueError('evidence universe mismatch')
  outs,led,stats=build_pair(label,baseline,gev,cev,a.outdir)
  cfg['pairs'][label]=stats
  cfg['outputs'][label]={k:{'path':p,'sha256':shafile(p)} for k,p in outs.items()}
  cfg['outputs'][label]['ledger']={'path':led,'sha256':shafile(led)}
 cp=os.path.join(a.outdir,'matched-slot-sensitivity-config.json');open(cp,'w').write(json.dumps(cfg,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'config':cp,'config_sha256':shafile(cp),'pairs':cfg['pairs'],'output_sha256':{x:{k:v['sha256'] for k,v in cfg['outputs'][x].items()} for x in cfg['outputs']}},indent=2,sort_keys=True))
if __name__=='__main__':main()
