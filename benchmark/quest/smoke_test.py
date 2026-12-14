#!/usr/bin/env python3
import json,tempfile,pathlib,subprocess,sys
with tempfile.TemporaryDirectory() as td:
 root=pathlib.Path(td);gold=root/'gold.jsonl';pred=root/'pred.jsonl';out=root/'out.json'
 gold.write_text(json.dumps({'query':'q1','docs':['a','b'],'metadata':{'template':'smoke'}})+'\n')
 pred.write_text(json.dumps({'query':'q1','docs':['a','x']})+'\n')
 subprocess.check_call([sys.executable,str(pathlib.Path(__file__).parent/'score.py'),'--gold',str(gold),'--pred',str(pred),'--out',str(out)],stdout=subprocess.DEVNULL)
 x=json.loads(out.read_text())['metrics'];assert x['precision']==0.5 and x['recall']==0.5 and x['f1']==0.5
 print(json.dumps({'ok':True,'smoke':'synthetic QUEST scorer passed'},sort_keys=True))
