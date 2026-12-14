#!/usr/bin/env python3
"""Write a content-addressed freeze manifest for the predeclared MuSiQue retrieval harness."""
import argparse,hashlib,json,time,sys
from pathlib import Path

def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--repo-root',required=True);ap.add_argument('--input-dir',required=True);ap.add_argument('--official-jsonl',required=True);ap.add_argument('--queries-jsonl',required=True);ap.add_argument('--out',required=True);a=ap.parse_args()
 root=Path(a.repo_root);files=[root/'benchmark/PREDECLARATION-untouched-cohort.md',root/'benchmark/Makefile.musique']+sorted((root/'benchmark/musique').glob('*.py'))
 inputs=[Path(a.input_dir)/x for x in ['musique_dev_processed.jsonl','eval_passages.jsonl','eval_dense.npy','eval_content_dense.npy','index.faiss','index_meta.faiss','musique-dev-inference-queries.jsonl']]+[Path(a.official_jsonl)]
 vers={'python':sys.version.split()[0]}
 for mod in ['numpy','tantivy','cupy','faiss']:
  try:
   m=__import__(mod);vers[mod]=str(getattr(m,'__version__','unknown'))
  except Exception:vers[mod]='unavailable'
 man={'schema_version':'musique-preexecution-freeze-v1','environment_versions':vers,'timestamp_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'code':{str(p.relative_to(root)):{'sha256':sha(p),'bytes':p.stat().st_size} for p in files},'inputs':{p.name:{'sha256':sha(p),'bytes':p.stat().st_size} for p in inputs},'test_access':'none','ranking_executed_after_freeze':False}
 payload=json.dumps(man,indent=2,sort_keys=True)+'\n';Path(a.out).write_text(payload)
 man2=dict(man);man2['freeze_manifest_sha256']=hashlib.sha256(payload.encode()).hexdigest();Path(a.out).write_text(json.dumps(man2,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'freeze_manifest_sha256':man2['freeze_manifest_sha256'],'files':len(files),'inputs':len(inputs)},sort_keys=True))
if __name__=='__main__':main()
