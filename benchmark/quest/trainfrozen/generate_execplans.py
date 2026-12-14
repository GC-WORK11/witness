#!/usr/bin/env python3
"""Generate canonical executable query-only iter9 plans from inference-only query rows."""
import argparse,hashlib,json,sys
from pathlib import Path
# Import the repository engine query parser. The pinned parser SHA is validated below.
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from witness_engine.queryparse import parse

GENERATOR_ID='witness-queryparse-6d56a3a'
GENERATOR_SHA256='6d3c851e9e66cef522e229e195ba91a103bbc6dad29ccc3b6fd0ea5cf70cffb8'
SCHEMA_VERSION='ic006-witness-executable-plan-6d56a3a-v1'
def canonical(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'))
def sha_file(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def normalize_clause(c):return {'keys':sorted(c.get('keys',[])),'residual':sorted(c.get('residual',[])),'raw':c.get('raw','')}
def normalize_plan(p):return {'positive_groups':[[normalize_clause(c) for c in g] for g in p.get('positive_groups',[])],'positive':[normalize_clause(c) for c in p.get('positive',[])],'negative':[normalize_clause(c) for c in p.get('negative',[])]}
def make_plan(query):
 if not isinstance(query,str) or not query.strip():raise ValueError('query must be nonempty string')
 p=normalize_plan(parse(query));core={'generator':GENERATOR_ID,'generator_sha256':GENERATOR_SHA256,'plan':p}
 return {'schema_version':SCHEMA_VERSION,'generator':GENERATOR_ID,'generator_sha256':GENERATOR_SHA256,'input_contract':'natural query string only','query':query,'plan':p,'plan_id':hashlib.sha256(canonical(core).encode()).hexdigest()}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('inputs');ap.add_argument('out');ap.add_argument('--expected-sha256');a=ap.parse_args()
 qp=Path(__file__).resolve().parents[3]/'witness_engine/queryparse.py'
 qp_sha=sha_file(qp)
 if qp_sha!=GENERATOR_SHA256:raise SystemExit(f'queryparse.py sha {qp_sha} != pinned {GENERATOR_SHA256}')
 rows=[]
 for line in open(a.inputs,encoding='utf8'):
  r=json.loads(line)
  if set(r)!={'query'}:raise ValueError('inference input row must contain exactly query')
  rows.append(make_plan(r['query']))
 with open(a.out,'w',encoding='utf8') as f:
  for r in rows:f.write(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n')
 got=sha_file(a.out)
 result={'rows':len(rows),'output_sha256':got,'queryparse_sha256':qp_sha}
 if a.expected_sha256:
  result['expected_sha256']=a.expected_sha256;result['exact']=got==a.expected_sha256
  if got!=a.expected_sha256:raise SystemExit(json.dumps(result,sort_keys=True))
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
