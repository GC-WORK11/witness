#!/usr/bin/env python3
"""Run a command while capturing active nvidia-smi GPU utilization/memory receipts.

The receipt is evidence tied to the subprocess lifetime. It is intentionally generic:
benchmark owners decide which command is a pinned control; this wrapper only proves
what the GPU did while that command ran.
"""
import argparse,subprocess,threading,time,json,os,hashlib,sys
from datetime import datetime,timezone

FIELDS=['timestamp','index','name','uuid','driver_version','utilization.gpu','utilization.memory','memory.used','memory.total','power.draw','temperature.gpu']
QUERY=','.join(FIELDS)

def utc():return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def sample():
 cmd=['nvidia-smi','--query-gpu='+QUERY,'--format=csv,noheader,nounits']
 cp=subprocess.run(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 if cp.returncode:return {'error':'nvidia-smi failed','stderr':cp.stderr.strip()[:500],'wall_time':utc()}
 rows=[]
 for line in cp.stdout.strip().splitlines():
  parts=[x.strip() for x in line.split(',')]
  if len(parts)==len(FIELDS):rows.append(dict(zip(FIELDS,parts)))
 return {'wall_time':utc(),'gpus':rows}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out-prefix',required=True);ap.add_argument('--interval',type=float,default=1.0);ap.add_argument('command',nargs=argparse.REMAINDER,help='command after --');a=ap.parse_args()
 cmd=a.command
 if cmd and cmd[0]=='--':cmd=cmd[1:]
 if not cmd:raise SystemExit('usage: gpu_receipts.py --out-prefix PFX [--interval 1] -- COMMAND ...')
 os.makedirs(os.path.dirname(a.out_prefix) or '.',exist_ok=True)
 samples=[];stop=False
 def loop():
  while not stop:
   samples.append(sample());time.sleep(a.interval)
 th=threading.Thread(target=loop,daemon=True);th.start()
 t0=time.perf_counter();started=utc()
 proc=subprocess.Popen(cmd)
 rc=proc.wait();ended=utc();seconds=time.perf_counter()-t0;stop=True;th.join(timeout=3)
 if not samples or samples[-1].get('wall_time')!=ended:samples.append(sample())
 sample_path=a.out_prefix+'-gpu-samples.jsonl'
 with open(sample_path,'w') as w:
  for r in samples:w.write(json.dumps(r,sort_keys=True,separators=(',',':'))+'\n')
 gpurows=[]
 for r in samples:
  for g in r.get('gpus',[]):
   try:gpurows.append((r.get('wall_time'),g,float(g['utilization.gpu']),float(g['utilization.memory']),float(g['memory.used']),float(g['memory.total']),g.get('uuid')))
   except Exception:pass
 summary={'schema_version':'gpu-active-receipt-v1','command':cmd,'started_utc':started,'ended_utc':ended,'seconds':seconds,'returncode':rc,'sample_interval_seconds':a.interval,'sample_count':len(samples),'samples_path':sample_path,'samples_sha256':shafile(sample_path),'gpus':sorted({x[6] for x in gpurows}),'peak_utilization_gpu_percent':max([x[2] for x in gpurows],default=None),'peak_memory_utilization_percent':max([x[3] for x in gpurows],default=None),'peak_memory_used_mib':max([x[4] for x in gpurows],default=None),'memory_total_mib':max([x[5] for x in gpurows],default=None),'active_gpu_evidence':bool(gpurows) and max([x[2] for x in gpurows],default=0)>0,'note':'active_gpu_evidence is false for idle or CPU-only commands; interpret with the pinned control manifest'}
 summary_path=a.out_prefix+'-gpu-receipt.json'
 with open(summary_path,'w') as f:json.dump(summary,f,indent=2,sort_keys=True);f.write('\n')
 print(json.dumps({'receipt':summary_path,'receipt_sha256':shafile(summary_path),'returncode':rc,'active_gpu_evidence':summary['active_gpu_evidence'],'peak_memory_used_mib':summary['peak_memory_used_mib'],'peak_utilization_gpu_percent':summary['peak_utilization_gpu_percent']},sort_keys=True))
 sys.exit(rc)
if __name__=='__main__':main()
