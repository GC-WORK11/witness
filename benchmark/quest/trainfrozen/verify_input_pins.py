#!/usr/bin/env python3
"""Fail-closed verification that a generated/input directory matches pins.json."""
import argparse,hashlib,json,sys
from pathlib import Path

def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--inputs',required=True);ap.add_argument('--report');a=ap.parse_args()
 root=Path(__file__).resolve().parent;pins=json.load(open(root/'pins.json'));inp=Path(a.inputs)
 required={
  'train_quarantined_jsonl':'train-quarantined.jsonl',
  'val_direct_candidates256':'quest-val-qdup-direct-candidates256.jsonl',
  'val_logic_candidates256':'quest-val-qdup-logic-candidates256.jsonl',
  'trainq_direct_candidates256':'quest-trainq-qdup-direct-candidates256.jsonl',
  'trainq_logic_candidates256':'quest-trainq-qdup-logic-candidates256.jsonl',
  'val_witness_execplans_iter9':'quest-val-witness-execplans-iter9.jsonl',
  'trainq_witness_execplans_iter9':'quest-trainq-witness-execplans-iter9.jsonl',
  'facets_jsonl':'quest-facets-v1.jsonl',
  'duplicate_titles_json':'quest-duplicate-titles.json',
 }
 errors=[];checked={}
 for key,name in required.items():
  p=inp/name
  if not p.exists():errors.append(f'missing {name}');continue
  got=sha(p);exp=pins['derived_input_sha256'][key];checked[name]={'sha256':got,'expected_sha256':exp,'match':got==exp}
  if got!=exp:
   if key=='facets_jsonl':
    # regeneration path: the deterministic regenerated export is valid only when raw bytes
    # match the deterministic pin AND the ordered semantic digest matches (chain binding).
    regen=pins.get('regenerated_export') or {}
    rawpin=regen.get('raw_sha256');sempin=regen.get('ordered_semantic_sha256')
    semok=False;semgot=None
    try:
     sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
     from extract_facets_portable import semantic_file_digest
     semgot,_=semantic_file_digest(str(p));semok=(semgot==sempin)
    except Exception as e:
     errors.append(f'{name} semantic digest could not be computed: {e}')
    checked[name]['regenerated_raw_match']=(got==rawpin)
    checked[name]['regenerated_semantic_sha256']=semgot
    checked[name]['regenerated_semantic_match']=semok
    if got==rawpin and semok:
     checked[name]['match']=True
     checked[name]['match_basis']='deterministic-regeneration-raw+semantic'
     continue
    errors.append(f'{name} sha256 {got} != pinned {exp} and fails deterministic regeneration pins (raw match {got==rawpin}, semantic match {semok})')
   else:
    errors.append(f'{name} sha256 {got} != pinned {exp}')
 for key,name in [('official_train_jsonl','train.jsonl'),('official_val_jsonl','val.jsonl')]:
  p=inp/name
  if not p.exists():errors.append(f'missing {name}');continue
  pinkey='train_jsonl' if 'train' in key else 'val_jsonl'
  got=sha(p);exp=pins['official_inputs_sha256'][pinkey];checked[name]={'sha256':got,'expected_sha256':exp,'match':got==exp}
  if got!=exp:errors.append(f'{name} sha256 {got} != official pin {exp}')
 result={'schema_version':'quest-trainfrozen-input-pins-v1','valid':not errors,'errors':errors,'inputs_checked':checked,'test_access':'none'}
 if a.report:
  rp=Path(a.report);rp.parent.mkdir(parents=True,exist_ok=True);rp.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'valid':not errors,'errors':errors},sort_keys=True))
 sys.exit(1 if errors else 0)
if __name__=='__main__':main()
