#!/usr/bin/env python3
"""Write machine-readable same-LLM abstention status; never fabricate reader metrics."""
import argparse,json,os,time
ap=argparse.ArgumentParser();ap.add_argument('--out',required=True);a=ap.parse_args()
os.makedirs(os.path.dirname(a.out) or '.',exist_ok=True)
status={
 'schema_version':'hotpotqa-same-llm-status-v1','created_epoch':time.time(),'status':'blocked_abstained',
 'end_to_end_metrics_reported':False,
 'answer_accuracy':None,'cost_per_question':None,'reader_latency_per_question':None,
 'reason':'no benchmark-usable exact provider model/version endpoint is verified under zero incremental cost; local neural inference is explicitly prohibited; gold-answer custody is not yet integrated',
 'exact_constraint':'No local neural inference under existing user constraint, no official test until freeze, no training/tuning on dev or test.',
 'current_amendment':'KEEP LOCAL NEURAL INFERENCE OFF — no local-reader path unless chain obtains an explicit benchmark-only exception from Govinda.',
 'abstention_semantics':'same-LLM answer accuracy/cost/latency are deliberately absent rather than fabricated; retrieval-only metrics are separate',
 'unblock_requirements':['verified zero-incremental-cost entitlement','one exact provider model identifier/version for all arms','frozen prompt/tokenizer/decode/context budget','gold-answer custody','predeclared scoring and abstention handling','raw request/response and exact reader text logging','test split sealed'],
 'test_accessed':False,'local_neural_inference':False,'paid_inference':False,
}
with open(a.out+'.tmp','w') as f:json.dump(status,f,indent=2,sort_keys=True);f.write('\n')
os.replace(a.out+'.tmp',a.out)
print(json.dumps({'out':a.out,'status':status['status']},sort_keys=True))
