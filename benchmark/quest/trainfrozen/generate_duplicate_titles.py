#!/usr/bin/env python3
"""Generate the pinned duplicate-title quarantine list from the canonical facet export."""
import argparse,hashlib,json
from pathlib import Path
EXPECTED='16aeed2e5281bfd5e015605a70f28535801b291b2157a497e542f1a9516782ca'
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('facets');ap.add_argument('out');ap.add_argument('--expected-sha256',default=EXPECTED);a=ap.parse_args()
 seen={};dups=[]
 with open(a.facets,encoding='utf8') as f:
  for i,line in enumerate(f):
   t=json.loads(line)['title']
   if t in seen:dups.append([i,t,seen[t]])
   else:seen[t]=i
 Path(a.out).write_text(json.dumps(dups))
 got=sha(a.out)
 print(json.dumps({'duplicate_rows':len(dups),'output_sha256':got,'expected_sha256':a.expected_sha256,'exact':got==a.expected_sha256},sort_keys=True))
 if got!=a.expected_sha256:raise SystemExit(1)
if __name__=='__main__':main()
