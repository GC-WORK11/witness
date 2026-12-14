#!/usr/bin/env python3
"""Emit the machine-readable MuSiQue reader/answer lane blocked status."""
import argparse,hashlib,json,time
from pathlib import Path

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--musique-dir',default=str(Path(__file__).resolve().parent));ap.add_argument('--out',required=True);a=ap.parse_args()
 base=Path(a.musique_dir);subset=base/'data'/'answer-subset-150.ids.txt'
 status={
  'schema_version':'musique-reader-blocked-status-v1',
  'status':'blocked',
  'reason':'same-LLM reader feasibility is not approved: no verified zero-overage hosted exact-model route with stable revision/rights/capacity, and local neural inference is prohibited',
  'answer_accuracy_reported':False,
  'retrieval_metrics_reproducible':True,
  'frozen_subset_sha256':hashlib.sha256(subset.read_bytes()).hexdigest(),
  'frozen_subset_rows':len(subset.read_text().splitlines()),
  'live_cloudflare_calls':0,
  'local_neural_inference':False,
  'paid_inference':'none',
  'test_access':'none',
  'timestamp_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
 }
 Path(a.out).parent.mkdir(parents=True,exist_ok=True);Path(a.out).write_text(json.dumps(status,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'status':'blocked','out':a.out},sort_keys=True))
if __name__=='__main__':main()
