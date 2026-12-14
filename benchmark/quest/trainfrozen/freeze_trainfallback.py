#!/usr/bin/env python3
"""Train-only freeze for the QUEST duplicate-quarantined direct+logic lexical RRF fallback.

Stage 1 selects depth/rrf_k/logic_weight on quarantined train at answer size 20.
Stage 2 selects fixed answer cardinality on quarantined train for that frozen fusion.
Validation is evaluated only after the train-derived configuration is frozen. No test access.
"""
import argparse
import hashlib
import json
import multiprocessing as mp
from pathlib import Path

DEPTHS=[64,128,256]
RRFS=[20.0,40.0,60.0,80.0,100.0,200.0]
WEIGHTS=[0.25,0.5,0.75,1.0,1.5,2.0,3.0,5.0]
KS=list(range(1,21))
ANSWER_SIZE_STAGE1=20

def load_jsonl(p):
    return [json.loads(x) for x in open(p,encoding='utf8')]

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<22),b''):h.update(b)
    return h.hexdigest()

def f1(gold,pred):
    gs=set(gold);ps=set(pred);tp=len(gs&ps)
    p=tp/len(ps) if ps else 0.0;r=tp/len(gs) if gs else 0.0
    return 2*p*r/(p+r) if tp else 0.0

def fuse_titles(d,l,w,rrf_k,depth):
    score={}
    for rank,t in enumerate(d[:depth],1):score[t]=score.get(t,0.0)+1.0/(rrf_k+rank)
    for rank,t in enumerate(l[:depth],1):score[t]=score.get(t,0.0)+w/(rrf_k+rank)
    return sorted(score,key=lambda x:(-score[x],x))

def prep(direct_path,logic_path):
    direct=load_jsonl(direct_path);logic=load_jsonl(logic_path)
    if len(direct)!=len(logic):raise ValueError('candidate row mismatch')
    rows=[]
    for i,(d,l) in enumerate(zip(direct,logic)):
        if d['query']!=l['query']:raise ValueError(f'query mismatch {i}')
        rows.append({'query':d['query'],'direct':[x['title'] for x in d['retrieval']], 'logic':[x['title'] for x in l['retrieval']]})
    return rows

# Worker state is initialized once per process to avoid repeated candidate conversion.
def init_worker(rows,gold):
    global W_ROWS,W_GOLD
    W_ROWS=rows;W_GOLD=gold

def eval_config(task):
    depth,rrf,w=task
    vals=[]
    for r,g in zip(W_ROWS,W_GOLD):
        vals.append(f1(g['docs'],fuse_titles(r['direct'],r['logic'],w,rrf,depth)[:ANSWER_SIZE_STAGE1]))
    return {'depth':depth,'rrf_k':rrf,'logic_weight':w,'train_f1_answer20':sum(vals)/len(vals)}

def main():
    ap=argparse.ArgumentParser()
    for x in ['train-direct','train-logic','val-direct','val-logic','train-gold','val-gold','out-prefix']:ap.add_argument('--'+x,required=True)
    ap.add_argument('--workers',type=int,default=8)
    a=ap.parse_args()
    train_gold=load_jsonl(a.train_gold);val_gold=load_jsonl(a.val_gold)
    train=prep(a.train_direct,a.train_logic);val=prep(a.val_direct,a.val_logic)
    for name,rows,gold in [('train',train,train_gold),('validation',val,val_gold)]:
        if len(rows)!=len(gold):raise ValueError(f'{name} row count mismatch')
        for i,(r,g) in enumerate(zip(rows,gold)):
            if r['query']!=g['query']:raise ValueError(f'{name} query mismatch {i}')
    configs=[(d,r,w) for d in DEPTHS for r in RRFS for w in WEIGHTS]
    with mp.Pool(a.workers,initializer=init_worker,initargs=(train,train_gold)) as pool:
        results=pool.map(eval_config,configs,chunksize=2)
    def tie_key(x):return (-x['train_f1_answer20'],x['depth'],x['rrf_k'],abs(x['logic_weight']-1.0),x['logic_weight'])
    ranked=sorted(results,key=tie_key);best=ranked[0]
    depth,rrf,w=best['depth'],best['rrf_k'],best['logic_weight']
    card=[]
    for k in KS:
        vals=[]
        for r,g in zip(train,train_gold):vals.append(f1(g['docs'],fuse_titles(r['direct'],r['logic'],w,rrf,depth)[:k]))
        card.append({'k':k,'train_f1':sum(vals)/len(vals)})
    bestk=min(card,key=lambda x:(-x['train_f1'],x['k']))
    frozen={'depth':depth,'rrf_k':rrf,'logic_weight':w,'answer_k':bestk['k']}
    splits={}
    outbase=Path(a.out_prefix)
    for split,rows,gold in [('trainq',train,train_gold),('validation',val,val_gold)]:
        outrows=[];predrows=[]
        for i,(r,g) in enumerate(zip(rows,gold)):
            fused=fuse_titles(r['direct'],r['logic'],w,rrf,depth)
            pred=fused[:bestk['k']]
            outrows.append({'i':i,'query':r['query'],'fusion':[{'rank':j+1,'title':t} for j,t in enumerate(fused)],'prediction':pred,'note':'gold joined only after train-frozen fusion/cardinality'})
            predrows.append({'query':r['query'],'docs':pred,'metadata':{}})
        vals=[f1(g['docs'],r['prediction']) for r,g in zip(outrows,gold)]
        precs=[];recs=[]
        for r,g in zip(outrows,gold):
            tp=len(set(r['prediction'])&set(g['docs']));pr=tp/len(set(r['prediction'])) if r['prediction'] else 0;rc=tp/len(set(g['docs'])) if g['docs'] else 0;precs.append(pr);recs.append(rc)
        splits[split]={'rows':len(rows),'f1':sum(vals)/len(vals),'precision':sum(precs)/len(precs),'recall':sum(recs)/len(recs),'empty_predictions':sum(not r['prediction'] for r in outrows),'exact_set_accuracy':sum(set(r['prediction'])==set(g['docs']) for r,g in zip(outrows,gold))/len(rows)}
        suffix='val' if split=='validation' else 'trainq'
        outbase.parent.mkdir(parents=True,exist_ok=True)
        with open(str(outbase)+f'-{suffix}.pred.jsonl','w',encoding='utf8') as pf:
            for r in predrows:pf.write(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n')
        Path(str(outbase)+f'-{suffix}.rows.json').write_text(json.dumps(outrows,indent=2,sort_keys=True)+'\n')
    manifest={
        'schema_version':'quest-qdup-hybrid-trainfrozen-fallback-v1',
        'selection_custody':'all selection decisions use quarantined train only; validation evaluated after freeze; no test rows accessed',
        'stage1':{'objective':'mean train F1 at fixed answer size 20','tie_break':'higher train F1, then lower depth, lower rrf_k, logic_weight closest to 1, then lower logic_weight','grid':{'depths':DEPTHS,'rrf_ks':RRFS,'logic_weights':WEIGHTS},'best':best,'top10':ranked[:10]},
        'stage2':{'objective':'mean train F1 by fixed answer cardinality for frozen stage1 fusion','tie_break':'higher train F1, then lower k','grid':KS,'best':bestk,'curve':card},
        'frozen_config':frozen,
        'input_sha256':{
            'train_direct':sha(a.train_direct),'train_logic':sha(a.train_logic),'validation_direct':sha(a.val_direct),'validation_logic':sha(a.val_logic),'train_gold':sha(a.train_gold),'validation_gold':sha(a.val_gold),
        },
        'splits':splits,
    }
    Path(str(outbase)+'.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'frozen_config':frozen,'splits':splits},indent=2,sort_keys=True))
if __name__=='__main__':main()
