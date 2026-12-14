#!/usr/bin/env python3
"""Train-selected fixed-cardinality variant of the witness-scored iter-6 proxy; validation sensitivity only."""
import json,sys,time
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).parent))
import witness_scored_iter6 as ws
from sql_over_facets_d012bd3 import sha

def load(p):return [json.loads(x) for x in open(p)]
def top_order(sc,k):
 """Exact top-k order by descending score, ties in corpus row order."""
 part=np.argpartition(-sc,k-1)[:k]
 part=part[np.lexsort((part,-sc[part]))]
 cut=float(sc[part[-1]]);selected_at_cut=int(np.sum(sc[part]==cut));total_at_cut=int(np.count_nonzero(sc==cut))
 if selected_at_cut==total_at_cut:return part
 hi=part[sc[part]>cut];hi=hi[np.lexsort((hi,-sc[hi]))]
 need=k-len(hi);eq=np.flatnonzero(sc==cut)[:need]
 return np.concatenate([hi,eq])
def metrics_from_order(order,goldpos,gold_total,k):
 top=set(int(x) for x in order[:k]);tp=sum(x in top for x in goldpos)
 p=tp/k if k else 0.0;r=tp/gold_total if gold_total else 0.0;f=2*p*r/(p+r) if tp else 0.0
 return p,r,f,tp
# The former machine-local experiment main() was removed. It hard-coded
# machine-local input paths and was not part of the reproducible benchmark.
# This module intentionally exposes only deterministic scoring helpers used by
# tune_cascade_trainfrozen.py.
