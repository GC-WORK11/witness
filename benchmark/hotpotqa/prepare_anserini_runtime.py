#!/usr/bin/env python3
"""Prepare pinned Anserini 0.25.0 fatjar from the pinned pyserini wheel."""
import argparse,hashlib,json,os,subprocess,sys,tempfile,time,zipfile
WHEEL='pyserini-0.25.0-py3-none-any.whl'
WHEEL_SHA='d807cfd8ea7c6e24b6f7ecd3f80d7dac64698b039abfc65ca10d194f6d49bd0b'
JAR_MEMBER='pyserini/resources/jars/anserini-0.25.0-fatjar.jar'
JAR_SHA='2fd149f56449de22993be8cd4dca6a77c78898c35422a0725ed03cccf71cd821'
def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--out',default='benchmark/benchmark-out/anserini-runtime/anserini-0.25.0-fatjar.jar');ap.add_argument('--manifest',default='benchmark/benchmark-out/anserini-runtime/manifest.json');ap.add_argument('--wheel',help='use an already downloaded pyserini wheel instead of pip download');a=ap.parse_args()
 t0=time.time();os.makedirs(os.path.dirname(a.out),exist_ok=True)
 errors=[]
 if os.path.exists(a.out) and shafile(a.out)==JAR_SHA:
  action='reused_exact'
 else:
  with tempfile.TemporaryDirectory(dir=os.path.dirname(a.out) or '.') as td:
   if a.wheel:wheel=a.wheel
   else:
    subprocess.run([sys.executable,'-m','pip','download','pyserini==0.25.0','--no-deps','-d',td],check=True)
    wheel=os.path.join(td,WHEEL)
   wsha=shafile(wheel)
   if wsha!=WHEEL_SHA:errors.append({'error':'wheel sha256 mismatch','expected':WHEEL_SHA,'actual':wsha})
   if not errors:
    with zipfile.ZipFile(wheel) as z:
     data=z.read(JAR_MEMBER)
    tmp=a.out+'.tmp'
    with open(tmp,'wb') as f:f.write(data)
    os.replace(tmp,a.out)
  action='downloaded_and_extracted'
 if os.path.exists(a.out):
  jsha=shafile(a.out)
  if jsha!=JAR_SHA:errors.append({'error':'jar sha256 mismatch','expected':JAR_SHA,'actual':jsha})
 else:errors.append({'error':'jar missing'})
 man={'schema_version':'ic006-anserini-runtime-manifest-v1','ok':not errors,'error_count':len(errors),'errors':errors,'action':action,'wheel':{'name':WHEEL,'sha256':WHEEL_SHA},'jar':{'path':a.out,'sha256':JAR_SHA,'bytes':os.path.getsize(a.out) if os.path.exists(a.out) else None},'seconds':time.time()-t0}
 os.makedirs(os.path.dirname(a.manifest),exist_ok=True)
 tmp=a.manifest+'.tmp';open(tmp,'w').write(json.dumps(man,indent=2,sort_keys=True)+'\n');os.replace(tmp,a.manifest)
 print(json.dumps({'ok':man['ok'],'error_count':len(errors),'jar':a.out,'jar_sha256':JAR_SHA,'manifest':a.manifest},indent=2,sort_keys=True))
 sys.exit(0 if not errors else 2)
if __name__=='__main__':main()
