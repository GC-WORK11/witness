#!/usr/bin/env bash
set -euo pipefail
split="$1"; outprefix="$2"; nq="$3"; jobs="$4"; qblock="${5:-64}"; threads="${6:-8}"
mkdir -p "${outprefix}.parts"
chunk=$(( (nq + jobs - 1) / jobs ))
pids=()
for j in $(seq 0 $((jobs-1))); do
  start=$((j*chunk)); [ "$start" -ge "$nq" ] && break
  cnt=$chunk; if [ $((start+cnt)) -gt "$nq" ]; then cnt=$((nq-start)); fi
  part=$(printf '%03d' "$j")
  python3 "$(dirname "$0")/retrieve_dense.py" --split "$split" --out-prefix "${outprefix}.parts/part${part}" --query-start "$start" --max-queries "$cnt" --query-block "$qblock" --blas-threads "$threads" > "${outprefix}.parts/part${part}.log" 2>&1 &
  pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
cat $(printf '%s ' "${outprefix}.parts"/part*.topk.jsonl) > "${outprefix}.topk.jsonl"
python3 - <<PY
import json,glob,hashlib,time
parts=sorted(glob.glob('${outprefix}.parts/part*.config.json'))
cfgs=[json.load(open(p)) for p in parts]
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
cfg={'schema_version':'ic006-beir-hotpotqa-dense-parallel-config-v1','split':'$split','jobs':$jobs,'query_block':$qblock,'blas_threads_per_part':$threads,'parts':cfgs,'part_count':len(cfgs),'merged_output':'${outprefix}.topk.jsonl','merged_output_sha256':sha('${outprefix}.topk.jsonl'),'note':'parts concatenated in ascending query-start order; every part used the same fixed tie policy and matmul block shape'}
open('${outprefix}.config.json','w').write(json.dumps(cfg,indent=2,sort_keys=True)+'\n')
print(json.dumps({'output':'${outprefix}.topk.jsonl','sha256':cfg['merged_output_sha256'],'parts':len(parts),'config_sha256':sha('${outprefix}.config.json')},indent=2))
PY
