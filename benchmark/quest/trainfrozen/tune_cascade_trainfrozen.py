#!/usr/bin/env python3
"""Joint train tuning of the weighted witness cascade threshold+cap with a pre-frozen train-derived hybrid fallback."""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
import witness_scored_iter6 as ws
from witness_scored_iter6_topk import top_order

def main():
    ap=argparse.ArgumentParser()
    for x in ['facets','duplicates','train-plans','train-gold','val-plans','val-gold','train-control-rows','val-control-rows','out-prefix']:ap.add_argument('--'+x,required=True)
    a=ap.parse_args();t0=time.time()
    docs,keydocs,fv=ws.build_store(a.facets,a.duplicates);n=len(docs);titles=[d['title'] for d in docs];pos={x:i for i,x in enumerate(titles)}
    splits={
        'trainq':(ws.load_rows(a.train_plans),ws.load_rows(a.train_gold),json.load(open(a.train_control_rows))),
        'val':(ws.load_rows(a.val_plans),ws.load_rows(a.val_gold),json.load(open(a.val_control_rows))),
    }
    terms,pat=ws.compile_residuals([splits['trainq'][0],splits['val'][0]]);resdocs=ws.residual_docs(fv,terms,pat)
    ths=[x/100 for x in range(50,101,5)];caps=list(range(5,33))
    def evalsplit(split,selected=None):
        plans,gold,ctrl=splits[split]
        rows=[];tune=[]
        for qi,(p,g,c) in enumerate(zip(plans,gold,ctrl)):
            if p['query']!=g['query'] or c['query']!=g['query']:raise ValueError(f'{split} query mismatch row {qi}')
            sc=ws.score_plan(p['plan'],keydocs,resdocs,n);ss=np.sort(sc);order=top_order(sc,32);gp=[pos[x] for x in g['docs'] if x in pos];gt=len(set(g['docs']));gset=set(gp)
            hitprefix=np.concatenate([[0],np.cumsum([1 if int(x) in gset else 0 for x in order])]);cf=ws.metrics(g['docs'],c['prediction'])[2]
            if selected is None:
                cell={'control_f1':cf}
                for th in ths:
                    above=int(n-np.searchsorted(ss,th,side='left'))
                    for cap in caps:
                        nn=min(above,cap)
                        if nn==0:sf=cf;wf=0
                        else:
                            tp=int(hitprefix[nn]);p0=tp/nn;r0=tp/gt if gt else 0;wf=2*p0*r0/(p0+r0) if tp else 0;sf=wf
                        cell[f'{th}|{cap}']={'system_f1':sf,'witness_count':nn,'witness_f1':wf,'fallback_used':nn==0}
                tune.append({'i':qi,'query':p['query'],'cells':cell})
            else:
                th,cap=selected;above=int(n-np.searchsorted(ss,th,side='left'));nn=min(above,cap)
                if nn==0:pred=c['prediction'];fallback=True;tp=0;wf=0
                else:
                    pred=[titles[int(x)] for x in order[:nn]];fallback=False;tp=int(hitprefix[nn]);p0=tp/nn;r0=tp/gt if gt else 0;wf=2*p0*r0/(p0+r0) if tp else 0
                gs=set(g['docs']);ps=set(pred);tp2=len(gs&ps);p2=tp2/len(ps) if ps else 0;r2=tp2/len(gs) if gs else 0;f2=2*p2*r2/(p2+r2) if tp2 else 0
                rows.append({'i':qi,'query':p['query'],'prediction':pred,'f1':f2,'witness_f1':wf,'witness_count':nn,'fallback_used':fallback,'control_f1':cf})
            if split=='trainq' and (qi+1)%200==0:print('train',qi+1,time.time()-t0,flush=True)
        return tune if selected is None else rows
    tune=evalsplit('trainq');means={}
    for th in ths:
        for cap in caps:means[f'{th}|{cap}']=sum(r['cells'][f'{th}|{cap}']['system_f1'] for r in tune)/len(tune)
    bestf=max(means.values());candidates=[k for k,v in means.items() if v==bestf];bestkey=min(candidates,key=lambda k:(float(k.split('|')[0]),int(k.split('|')[1])));th,cap=bestkey.split('|');selected=(float(th),int(cap))
    out={'schema_version':'ic006-iter9-witnesscap-trainfrozen-fallback-tuning-v1','fallback_config':'quest-qdup-hybrid-trainfrozen-fallback depth256/rrf40/logic_weight0.75/k14','selected_key':bestkey,'selected_threshold':selected[0],'selected_cap':selected[1],'train_selected_mean_f1':bestf,'grid_mean_system_f1':means,'splits':{}}
    for split in ['trainq','val']:
        rows=evalsplit(split,selected);out['splits'][split]={'mean_f1':sum(r['f1'] for r in rows)/len(rows),'fallback_rows':sum(r['fallback_used'] for r in rows),'rows':len(rows)}
        Path(str(a.out_prefix)+f'-{split}.rows.json').write_text(json.dumps(rows,indent=2,sort_keys=True)+'\n')
        if split=='val':
            with open(str(a.out_prefix)+'-val.pred.jsonl','w') as pf:
                for r in rows:pf.write(json.dumps({'query':r['query'],'docs':r['prediction'],'metadata':{}},sort_keys=True)+'\n')
    out['seconds']=time.time()-t0
    Path(str(a.out_prefix)+'.json').write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'selected':bestkey,'train':out['splits']['trainq']['mean_f1'],'val':out['splits']['val']['mean_f1'],'seconds':out['seconds']},sort_keys=True))
if __name__=='__main__':main()
