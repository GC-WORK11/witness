#!/usr/bin/env python3
"""Bounded end-to-end smoke of the portable HotpotQA reproduction path.

Uses synthetic non-benchmark rows, so it validates mechanics and interfaces only.
It deliberately creates no qrels file under the generation input tree; scoring qrels
live outside that tree and are used only at the final scoring step.
"""
import argparse,hashlib,json,os,shlex,subprocess,sys,time

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def run(step,cmd,cwd,logdir,env=None,timeout=900):
 t=time.time();e=os.environ.copy()
 if env:e.update(env)
 cp=subprocess.run(cmd,cwd=cwd,env=e,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout)
 os.makedirs(logdir,exist_ok=True)
 lp=os.path.join(logdir,step+'.log')
 with open(lp,'w') as f:f.write('$ '+' '.join(shlex.quote(x) for x in cmd)+'\n'+cp.stdout)
 rec={'step':step,'cmd':cmd,'returncode':cp.returncode,'seconds':time.time()-t,'log':lp,'log_sha256':shafile(lp)}
 if cp.returncode:raise RuntimeError(json.dumps(rec,indent=2))
 return rec

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--repo-root',default=os.getcwd())
 ap.add_argument('--out',default='benchmark/benchmark-out/hotpotqa-smoke')
 ap.add_argument('--wheel',default=os.environ.get('PYSERINI_WHEEL',''))
 ap.add_argument('--skip-anserini',action='store_true',help='validate Python stages only; writes ok=false for complete smoke')
 a=ap.parse_args()
 root=os.path.abspath(a.repo_root);out=os.path.abspath(os.path.join(root,a.out))
 hp=os.path.join(root,'benchmark','hotpotqa');py=sys.executable
 os.makedirs(out,exist_ok=True)
 steps=[];artifacts={};t0=time.time()
 base=os.path.join(root,'data','smoke-hotpotqa','hotpotqa')
 qrels=os.path.join(root,'data','smoke-hotpotqa','scoring-qrels-dev.parquet')
 def add(name,cmd,**kw):
  steps.append(run(name,cmd,root,os.path.join(out,'logs'),**kw))
 add('00a-acquisition-dry-run-no-test',[py,hp+'/acquire_hotpotqa_inputs.py','--dest',base,'--manifest',out+'/acquisition-dry-run-manifest.json','--dry-run'])
 add('00-make-smoke-inputs',[py,hp+'/make_smoke_inputs.py','--out',base,'--qrels-out',qrels])
 if os.path.exists(os.path.join(base,'qrels')):raise RuntimeError('generation input tree unexpectedly contains qrels')
 cache=out+'/dense-cache';os.makedirs(cache,exist_ok=True)
 add('01-build-dense-cache',[py,hp+'/build_dense_cache.py','--base',base,'--out',cache])
 dense500=out+'/dense-dev-top500'
 add('02-retrieve-dense500',[py,hp+'/retrieve_dense.py','--split','dev','--base',base,'--cache',cache,'--out-prefix',dense500,'--query-block','2','--topk','500','--blas-threads','1'])
 ind=out+'/independent'
 add('03-generate-independent-graph',[py,hp+'/generate_independent_graph.py','--base',base,'--out',ind,'--workers','2','--expected-corpus-rows','600'])
 add('04a-deepcontrol-adapter-selftest',[py,hp+'/run_deep_control.py','--selftest'])
 add('04-assemble-independent-graph',[py,hp+'/assemble_independent_graph.py','--base',base,'--out',ind,'--expected-corpus-rows','600','--expected-dev-queries','4'])
 artifacts['independent_generation_manifest']=ind+'/independent-generation-manifest.json'
 if a.skip_anserini:
  ok=False;reason='skip_anserini requested'
 else:
  runtime=out+'/anserini-runtime';jar=runtime+'/anserini-0.25.0-fatjar.jar'
  cmd=[py,hp+'/prepare_anserini_runtime.py','--out',jar,'--manifest',runtime+'/manifest.json']
  if a.wheel:cmd += ['--wheel',a.wheel]
  add('05-prepare-anserini-runtime',cmd,timeout=1200)
  add('06-index-anserini',['bash',hp+'/index_anserini_exact.sh',ind+'/anserini-collection',out+'/anserini-index','2',jar],timeout=1200)
  bm25500=out+'/bm25-dev-top500'
  add('07-search-bm25-500',['bash',hp+'/run_anserini_exact.sh',out+'/anserini-index',ind+'/anserini-topics/dev.tsv',bm25500,'500','2',jar],timeout=1200)
  dense100=out+'/dense-dev-top100';bm25100=out+'/bm25-dev-top100'
  add('08-truncate-dense100',[py,hp+'/truncate_topk.py',dense500+'.topk.jsonl',dense100+'.topk.jsonl','--topk','100'])
  add('09-truncate-bm25-100',[py,hp+'/truncate_topk.py',bm25500+'.topk.jsonl',bm25100+'.topk.jsonl','--topk','100'])
  fusion100=out+'/fusion-dev-top100'
  # Correct scaled-down semantics: min-max normalize over the complete depth-500
  # dense/BM25 inputs, fuse alpha=.75, and only then select the final top100.
  add('10-fuse-normsum-alpha075-fulldepth-inputs',[py,hp+'/fuse_rankings.py','--dense',dense500+'.topk.jsonl','--bm25',bm25500+'.topk.jsonl','--method','normsum','--param','0.75','--topk','100','--out-prefix',fusion100])
  fusion500=out+'/fusion-dev-top500'
  add('10a-fuse-normsum-full500-order',[py,hp+'/fuse_rankings.py','--dense',dense500+'.topk.jsonl','--bm25',bm25500+'.topk.jsonl','--method','normsum','--param','0.75','--topk','500','--out-prefix',fusion500])
  iv=out+'/intervention/run';os.makedirs(os.path.dirname(iv),exist_ok=True)
  add('11-independent-interventions',[py,hp+'/run_independent_intervention.py',ind+'/independent-edges-adj.pkl',ind+'/independent-corpus-lowered.pkl',base,iv,dense100+'.topk.jsonl','dense',fusion100+'.topk.jsonl','fusion'],timeout=1200)
  deep=out+'/true-control-pool.jsonl'
  add('12-true-same-depth-control-pool',[py,hp+'/build_true_deep_control_pool.py','--full-fusion',fusion500+'.topk.jsonl','--out',deep])
  ctl=out+'/intervention/control'
  add('13-deepcontrol',[py,hp+'/run_deep_control.py',base,ind+'/independent-corpus-lowered.pkl',fusion100+'.topk.jsonl',deep,iv+'-evidence-fusion_independent_graph.jsonl',ctl,'smoke_deepcontrol'],timeout=1200)
  add('14-validate-deepcontrol',[py,hp+'/validate_deepcontrol.py',fusion100+'.topk.jsonl',ctl+'-rankings-smoke_deepcontrol.rankconsistent.jsonl',ctl+'-evidence-smoke_deepcontrol.jsonl',deep,out+'/deepcontrol-validation.json'])
  add('15-matched-slot-sensitivity',[py,hp+'/build_matched_slot_sensitivity.py','--baseline',fusion100+'.topk.jsonl','--graph-evidence',iv+'-evidence-fusion_independent_graph.jsonl','--control-evidence',ctl+'-evidence-smoke_deepcontrol.jsonl','--label','smoke','--outdir',out+'/intervention'])
  add('16-strict-score',[py,hp+'/score.py','--qrels',qrels,'--ranking',fusion100+'.topk.jsonl','--label','fusion','--ranking',iv+'-rankings-fusion_independent_graph.rankconsistent.jsonl','--label','graph','--ranking',ctl+'-rankings-smoke_deepcontrol.rankconsistent.jsonl','--label','deepcontrol','--out',out+'/smoke-metrics.json','--boots','50'],timeout=1200)
  artifacts.update({'fusion100':fusion100+'.topk.jsonl','graph_rankconsistent':iv+'-rankings-fusion_independent_graph.rankconsistent.jsonl','deepcontrol_rankconsistent':ctl+'-rankings-smoke_deepcontrol.rankconsistent.jsonl','metrics':out+'/smoke-metrics.json','deepcontrol_validation':out+'/deepcontrol-validation.json','matched_slot_config':out+'/intervention/matched-slot-sensitivity-config.json'})
  ok=True;reason='complete'
 for k,p in list(artifacts.items()):
  if os.path.exists(p):artifacts[k]={'path':p,'sha256':shafile(p),'bytes':os.path.getsize(p)}
  else:artifacts[k]={'path':p,'missing':True}
 summary={'schema_version':'ic006-hotpotqa-reproduce-smoke-v1','ok':ok,'reason':reason,'synthetic_only':True,'effectiveness_evidence':False,'generation_qrels_present':os.path.exists(os.path.join(base,'qrels')),'qrels_isolation':'no qrels file exists under smoke generation base; scorer qrels live outside generation tree and are used only in final strict-score step','test_accessed':False,'seconds':time.time()-t0,'steps':steps,'artifacts':artifacts}
 sp=out+'/smoke-summary.json';open(sp,'w').write(json.dumps(summary,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'ok':ok,'summary':sp,'summary_sha256':shafile(sp),'seconds':summary['seconds'],'steps':len(steps)},indent=2,sort_keys=True))
if __name__=='__main__':main()
