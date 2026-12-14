#!/usr/bin/env python3
"""Synthetic exact-transfer smoke tests; no benchmark rows or gold data."""
import random,string,sys
from pathlib import Path
import os
pilot_dir=os.environ.get('HOTPOTQA_PILOT_DIR',str(Path(__file__).resolve().parents[1]/'hotpotqa'))
sys.path.insert(0,pilot_dir)
from pilot_v5 import augment_v5
from run_retrieval import augment_v5_exact

class V4:
 def __init__(self,g):self.fwd=g['fwd'];self.rev=g['rev'];self.corpus=g['lowered'];self._shuffle_map=None
 def fetch(self,d):return self.corpus.get(d)

def one(seed):
 rng=random.Random(seed);docs=[f'd{i:03x}' for i in range(140)]
 words=['alpha','beta','gamma','delta','bridge','movie','person','place','common']
 low={d:(' '.join(rng.choice(words) for _ in range(30))) for d in docs}
 fwd={};rev={}
 for d in docs:
  ts=rng.sample([x for x in docs if x!=d],8);fwd[d]=[(x,'Surface',0,1) for x in ts]
  for x in ts:rev.setdefault(x,[]).append(d)
 return {'fwd':fwd,'rev':rev,'lowered':low}

def main():
 for seed in range(25):
  g=one(seed);v=V4(g);rng=random.Random(1000+seed);docs=list(g['lowered']);base=docs[:100];rows=[(d,1.0/(i+1)) for i,d in enumerate(base)]
  q='what alpha beta bridge?' if seed%2 else 'who alpha omega?'
  a=augment_v5(v,q,rows,mode='graph');b=augment_v5_exact(g,q,rows)
  if a[0]!=b[0] or a[1]!=b[1] or a[2]!=b[2]:
   print('mismatch',seed,a,b);raise SystemExit(1)
 print('synthetic-transfer-pass')
if __name__=='__main__':main()
