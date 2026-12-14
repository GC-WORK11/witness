#!/usr/bin/env python3
"""Dependency-light mirror of the official QUEST set precision/recall/F1 evaluator.

Use the upstream official evaluator for final cross-checks; this script exists so the
harness has a deterministic smoke-testable scorer without the full google-research tree.
"""
import argparse,json,collections

def read(path):
 out=[]
 with open(path,encoding='utf8') as f:
  for line in f:
   if line.strip():out.append(json.loads(line))
 return out

def metrics(gold,pred):
 pmap={x['query']:x for x in pred};rows=[]
 for g in gold:
  q=g['query']
  if q not in pmap:raise KeyError(f'missing prediction for query: {q}')
  p=set(pmap[q].get('docs') or []);gg=set(g.get('docs') or [])
  if not gg:raise ValueError('gold example has zero docs')
  tp=len(p&gg);fp=len(p-gg);fn=len(gg-p)
  if tp:
   prec=tp/(tp+fp);rec=tp/(tp+fn);f1=2*prec*rec/(prec+rec)
  else:prec=rec=f1=0.0
  rows.append({'query':q,'precision':prec,'recall':rec,'f1':f1,'template':(g.get('metadata') or {}).get('template')})
 return rows

def summarize(rows):
 out={}
 for key in ['precision','recall','f1']:
  out[key]=sum(r[key] for r in rows)/len(rows)
 by=collections.defaultdict(list)
 for r in rows:by[r['template']].append(r)
 out['by_template']={str(k):{m:sum(r[m] for r in v)/len(v) for m in ['precision','recall','f1']} for k,v in sorted(by.items(),key=lambda x:str(x[0]))}
 out['queries']=len(rows)
 return out

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--gold',required=True);ap.add_argument('--pred',required=True);ap.add_argument('--out');a=ap.parse_args()
 rows=metrics(read(a.gold),read(a.pred));res={'schema_version':'ic006-quest-score-mirror-v1','metrics':summarize(rows)}
 txt=json.dumps(res,indent=2,sort_keys=True)+'\n'
 if a.out:open(a.out,'w').write(txt)
 print(txt,end='')
if __name__=='__main__':main()
