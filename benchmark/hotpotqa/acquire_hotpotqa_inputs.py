#!/usr/bin/env python3
"""Atomic pinned acquisition for public HotpotQA inputs.

Default custody is deliberately generation-safe: corpus shards plus dev queries/qrels only.
Test files are never downloaded or opened. Train files are optional and off by default.
"""
import argparse, hashlib, json, os, shutil, sys, tempfile, time

REPO='CohereLabs/beir-embed-english-v3'
REV='f018922a46a51388348a307ec2fef28019a33026'
PINS={
 'corpus/0000.parquet':'6462fc6e8349973a744bfd55e297d4f9f7008810cb0f9de918c6360893d624f7',
 'corpus/0001.parquet':'177e1ddf749554d9bed2b684fa4a4c224f2af574a5af0ec573eea72a10afa0bd',
 'corpus/0002.parquet':'fa91f45cd0658187b820605b027961db9943d84b709c4ff42233e73b3cda224d',
 'corpus/0003.parquet':'93004a92651cd257ff61b8f44be2517c2b0277fb5fb32656ea8dc6acfc7a18fc',
 'corpus/0004.parquet':'4487d87e34fb28f450dd41d6f359fb55afd392d1d4a5c252ab49263d74d9f9b1',
 'corpus/0005.parquet':'48d3181044f29bf4ffecd519851de14f0b3ce60e7c67db5b50889b3747d510f4',
 'queries/dev.parquet':'3bf94e909f9c2d069e422dcba5d34d03a2c8d99530aa0cbfb81c1029cf2cb1b4',
 'qrels/dev.parquet':'64160cccaccbd85b374a5c06d1f60e93f1f833098d7ff24720f58dc6af5bc439',
 'queries/train.parquet':'00ee23b7ded32894a385ee61b6f113a49d1c9ce55ab5540185d1985304542240',
 'qrels/train.parquet':'7f1a975882326fd1fc5cc1c997560b2e745b0e816653976ab48829642d3e5a9b',
}

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def atomic_copy(src,dst):
 os.makedirs(os.path.dirname(dst),exist_ok=True)
 fd,tmp=tempfile.mkstemp(prefix=os.path.basename(dst)+'.',suffix='.tmp',dir=os.path.dirname(dst))
 os.close(fd)
 try:
  shutil.copyfile(src,tmp)
  os.replace(tmp,dst)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('--dest',default='data/beir-cohere/hotpotqa-src/hotpotqa')
 ap.add_argument('--manifest',default='benchmark/benchmark-out/hotpotqa/input-manifest.json')
 ap.add_argument('--include-train',action='store_true')
 ap.add_argument('--train-inputs-only',action='store_true',help='download only pinned train queries/qrels for scoring frozen train artifacts')
 ap.add_argument('--no-qrels',action='store_true',help='omit dev qrels custody copy; generation never reads qrels either way')
 ap.add_argument('--dry-run',action='store_true')
 a=ap.parse_args()
 if a.train_inputs_only:
  files=['queries/train.parquet','qrels/train.parquet']
 else:
  files=[f'corpus/{i:04d}.parquet' for i in range(6)]+['queries/dev.parquet']
  if not a.no_qrels:files.append('qrels/dev.parquet')
  if a.include_train:files += ['queries/train.parquet','qrels/train.parquet']
 if any(x.startswith('qrels/test') or x.startswith('queries/test') for x in files):raise AssertionError('test acquisition policy violation')
 plan=[];errors=[];t0=time.time()
 for rel in files:
  dst=os.path.join(a.dest,rel);expected=PINS[rel]
  existing=shafile(dst) if os.path.exists(dst) else None
  plan.append({'path':rel,'dest':dst,'expected_sha256':expected,'existing_sha256':existing,'reused_exact':existing==expected})
 if a.dry_run:
  result={'ok':True,'dry_run':True,'files':plan,'test_accessed':False,'policy':'never fetch or open test inputs'}
  print(json.dumps(result,indent=2,sort_keys=True));return
 from huggingface_hub import hf_hub_download
 records=[]
 for item in plan:
  rel=item['path'];dst=item['dest'];expected=item['expected_sha256']
  if item['reused_exact']:
   records.append({**item,'action':'reused_exact'});continue
  src=hf_hub_download(repo_id=REPO,repo_type='dataset',revision=REV,filename='hotpotqa/'+rel)
  got=shafile(src)
  if got!=expected:
   errors.append({'path':rel,'error':'downloaded sha256 mismatch','expected':expected,'actual':got})
   continue
  atomic_copy(src,dst)
  final=shafile(dst)
  if final!=expected:errors.append({'path':rel,'error':'installed sha256 mismatch','expected':expected,'actual':final})
  records.append({**item,'action':'downloaded_atomic','actual_sha256':final})
 os.makedirs(os.path.dirname(a.manifest),exist_ok=True)
 man={
  'schema_version':'ic006-hotpotqa-input-acquisition-manifest-v1','ok':not errors,'error_count':len(errors),'errors':errors,
  'dataset':{'repo_id':REPO,'repo_type':'dataset','revision':REV,'config':'hotpotqa'},
  'files':records,'include_train':bool(a.include_train or a.train_inputs_only),'train_inputs_only':bool(a.train_inputs_only),'dev_qrels_custody':(not a.no_qrels and not a.train_inputs_only),
  'no_test_policy':'test parquet/qrels are never downloaded, opened, retrieved, or scored by this harness',
  'qrels_isolation':'dev qrels are acquired only for scoring custody; generation scripts do not accept or read qrels paths',
  'seconds':time.time()-t0,'test_accessed':False,
 }
 tmp=a.manifest+'.tmp'
 with open(tmp,'w') as f:json.dump(man,f,indent=2,sort_keys=True);f.write('\n')
 os.replace(tmp,a.manifest)
 print(json.dumps({'ok':man['ok'],'error_count':len(errors),'manifest':a.manifest,'manifest_sha256':shafile(a.manifest),'files':len(records),'test_accessed':False},indent=2,sort_keys=True))
 sys.exit(0 if not errors else 2)
if __name__=='__main__':main()
