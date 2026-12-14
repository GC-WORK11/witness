#!/usr/bin/env python3
"""Fail-closed verification for pinned QUEST train-frozen fallback/cascade reproduction."""
import argparse,hashlib,json,sys
from pathlib import Path

def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def close(a,b,tol=1e-12):return abs(float(a)-float(b))<=tol

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--inputs',required=True);ap.add_argument('--out',required=True);ap.add_argument('--report',required=True);a=ap.parse_args()
 root=Path(__file__).resolve().parent;pins=json.load(open(root/'pins.json'));inp=Path(a.inputs);out=Path(a.out)
 errors=[];checked={};outputs_checked={}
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
 for key,name in required.items():
  p=inp/name
  if not p.exists():errors.append(f'missing input {name}');continue
  got=sha(p);exp=pins['derived_input_sha256'][key];checked[key]={'path':str(p),'sha256':got,'expected_sha256':exp,'match':got==exp}
  if got!=exp:errors.append(f'{name} sha256 {got} != pinned {exp}')
 # Official val hash is checked separately when present.
 val=inp/'val.jsonl'
 if val.exists():
  got=sha(val);exp=pins['official_inputs_sha256']['val_jsonl'];checked['official_val_jsonl']={'sha256':got,'expected_sha256':exp,'match':got==exp}
  if got!=exp:errors.append(f'val.jsonl sha256 {got} != official pin {exp}')
 else:errors.append('missing input val.jsonl')
 fb_manifest=out/'quest-qdup-hybrid-trainfrozen-fallback.json'
 casc_manifest=out/'quest-iter9-witnesscap-trainfrozen-tunedfallback.json'
 fb_pred=out/'quest-qdup-hybrid-trainfrozen-fallback-val.pred.jsonl'
 casc_pred=out/'quest-iter9-witnesscap-trainfrozen-tunedfallback-val.pred.jsonl'
 for p,label in [(fb_manifest,'fallback manifest'),(casc_manifest,'cascade manifest'),(fb_pred,'fallback validation predictions'),(casc_pred,'cascade validation predictions')]:
  if not p.exists():errors.append(f'missing {label}: {p}')
 if not errors:
  fb=json.load(open(fb_manifest));ca=json.load(open(casc_manifest))
  if fb['frozen_config']!=pins['expected_fallback']['frozen_config']:errors.append(f"fallback config {fb['frozen_config']} != pinned {pins['expected_fallback']['frozen_config']}")
  if not close(fb['splits']['validation']['f1'],pins['expected_fallback']['validation_f1']):errors.append(f"fallback validation F1 {fb['splits']['validation']['f1']} != pinned {pins['expected_fallback']['validation_f1']}")
  if not close(ca['splits']['val']['mean_f1'],pins['expected_cascade']['validation_f1']):errors.append(f"cascade validation F1 {ca['splits']['val']['mean_f1']} != pinned {pins['expected_cascade']['validation_f1']}")
  if ca['selected_threshold']!=pins['expected_cascade']['threshold'] or ca['selected_cap']!=pins['expected_cascade']['cap']:errors.append('cascade threshold/cap differ from train-selected pins')
  if ca['splits']['val']['fallback_rows']!=pins['expected_cascade']['validation_fallback_rows']:errors.append('cascade validation fallback row count differs from pin')
  for p,key,section in [(fb_pred,'validation_pred_sha256','expected_fallback'),(casc_pred,'validation_pred_sha256','expected_cascade')]:
   got=sha(p);exp=pins[section][key];outputs_checked[p.name]={'sha256':got,'expected_sha256':exp,'match':got==exp}
   if got!=exp:errors.append(f'{p.name} sha256 {got} != pinned {exp}')
  outputs_checked['fallback_manifest']={'frozen_config':fb['frozen_config'],'validation_f1':fb['splits']['validation']['f1']}
  outputs_checked['cascade_manifest']={'threshold':ca['selected_threshold'],'cap':ca['selected_cap'],'validation_f1':ca['splits']['val']['mean_f1'],'validation_fallback_rows':ca['splits']['val']['fallback_rows']}
 result={'schema_version':'quest-trainfrozen-reproduction-verification-v1','valid':not errors,'errors':errors,'inputs_checked':checked,'outputs_checked':outputs_checked,'expected_effect':pins['effect_and_losses'],'same_llm_parity':pins['same_llm_parity'],'timing_policy':pins['timing_policy'],'test_custody':pins['split_custody']}
 rp=Path(a.report);rp.parent.mkdir(parents=True,exist_ok=True);rp.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'valid':result['valid'],'errors':errors,'report':str(rp)},sort_keys=True))
 sys.exit(1 if errors else 0)
if __name__=='__main__':main()
