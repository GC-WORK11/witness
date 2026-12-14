#!/usr/bin/env python3
"""Materialize QUEST train-quarantined and inference-only custody files.

The three dropped train row indices are pinned split-custody quarantine decisions carried
from the original train-freeze artifact. They are row positions in the official train.jsonl;
no test rows are read or required.
"""
import argparse,hashlib,json
from pathlib import Path

DROP_INDICES=[495,1168,1277]
EXPECTED={
 'train-quarantined.jsonl':'9ca38a80d5198a9d03ac84aedbead12bc8ff6093e9bfbb32f605837c41800bb9',
 'quest-train-quarantined.inputs.jsonl':'56bd0e3715d428e44e37e0139c75254b8f4f140b44739c0b1cb99be652748bff',
 'quest-val.inputs.jsonl':'f0fd5f6abf8d26b03f006f4d4ad3c238f3b7df6b247b7c70b046937fe7c090da',
}
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def rows(p):return [json.loads(x) for x in open(p,encoding='utf8')]
def write_jsonl(p,rows,ensure_ascii=False):
 with open(p,'w',encoding='utf8') as f:
  for r in rows:f.write(json.dumps(r,ensure_ascii=ensure_ascii,sort_keys=True)+'\n')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--train',required=True);ap.add_argument('--val',required=True);ap.add_argument('--out-dir',required=True);a=ap.parse_args()
 out=Path(a.out_dir);out.mkdir(parents=True,exist_ok=True)
 tr=rows(a.train);va=rows(a.val)
 dropped=[{'index':i,'query':tr[i]['query']} for i in DROP_INDICES]
 keep=[r for i,r in enumerate(tr) if i not in set(DROP_INDICES)]
 write_jsonl(out/'train-quarantined.jsonl',keep)
 write_jsonl(out/'quest-train-quarantined.inputs.jsonl',[{'query':r['query']} for r in keep])
 write_jsonl(out/'quest-val.inputs.jsonl',[{'query':r['query']} for r in va],ensure_ascii=True)
 hashes={p.name:sha(p) for p in [out/'train-quarantined.jsonl',out/'quest-train-quarantined.inputs.jsonl',out/'quest-val.inputs.jsonl']}
 errors=[]
 for k,v in hashes.items():
  if v!=EXPECTED[k]:errors.append(f'{k} sha {v} != pinned {EXPECTED[k]}')
 manifest={'schema_version':'quest-train-custody-v1','drop_indices':DROP_INDICES,'dropped_train_queries':dropped,'rows':{'official_train':len(tr),'train_quarantined':len(keep),'validation':len(va)},'output_sha256':hashes,'expected_sha256':EXPECTED,'hash_exact':not errors,'errors':errors,'test_access':'none','input_contract':'inference-only rows contain exactly the natural query field; train input JSONL preserves UTF-8, validation input JSONL uses JSON ASCII escapes to match the pinned custody artifact'}
 (out/'custody-manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
 print(json.dumps(manifest,sort_keys=True))
 if errors:raise SystemExit(1)
if __name__=='__main__':main()
