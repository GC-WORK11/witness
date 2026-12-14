#!/usr/bin/env python3
"""Logic-aware lexical BM25 validation control for QUEST.
Uses only the natural query string at inference. This is a transparent heuristic control,
not a claim of symbolic correctness or a substitute for dense retrieval/reader systems.
"""
import argparse, json, re, time
from pathlib import Path
import tantivy
import sys
sys.path.insert(0,str(Path(__file__).parent))
from quest_tantivy_bm25 import terms, metrics

def clean(q):
 q=q.strip()
 q=re.sub(r'^(what are|list)\s+','',q,flags=re.I)
 q=q.rstrip('?.').strip()
 return q

def split_union(text):
 # QUEST natural language does not parenthesize atoms. Treat every explicit "or" as a union boundary;
 # this deliberately fails on atomic labels containing "or" and is measured rather than hidden.
 parts=[p.strip(' ,') for p in re.split(r'\s+or\s+',text,flags=re.I)]
 return [p for p in parts if p]

def parse_query(q):
 """Return nested boolean-ish structure. Conservative explicit-syntax parser."""
 text=clean(q)
 # Exclusion markers. only first explicit marker; nested cases are rare in validation.
 excl=[]; base=text
 for pat in [r'\s+but\s+not\s+', r'\s+that\s+are\s+not\s+', r'\s+excluding\s+', r'\s+except\s+', r'\s+not\s+(?=about\b|set\b|in\b|from\b|of\b)']:
  m=re.search(pat,base,flags=re.I)
  if m:
   excl=[x for x in split_union(base[m.end():])]
   base=base[:m.start()].strip(' ,')
   break
 # Explicit intersection markers.
 inter=None
 for pat in [r'\s+that\s+are\s+also\s+both\s+', r'\s+that\s+are\s+also\s+', r'\s+and\s+also\s+']:
  m=re.search(pat,base,flags=re.I)
  if m:
   first=base[:m.start()].strip(' ,')
   rest=base[m.end():].strip(' ,')
   # "both X and Y"; avoid splitting conjunctions inside the first atom.
   pieces=[first]
   if re.search(r'\bboth\b',pat,re.I):
    pieces += [x.strip(' ,') for x in re.split(r'\s+and\s+',rest,flags=re.I) if x.strip(' ,')]
   else:
    pieces += split_union(rest) if ' or ' in rest.lower() else [rest]
   inter=[p for p in pieces if p]
   break
 if inter is None:
  inter=split_union(base)
  if len(inter)==1: return {'op':'atom','text':inter[0],'exclude':excl}
  return {'op':'or','clauses':[{'op':'atom','text':x} for x in inter],'exclude':excl}
 return {'op':'and','clauses':[{'op':'atom','text':x} for x in inter],'exclude':excl}

def retrieve_atom(idx,searcher,text,limit,mode,title_boost):
 ts=terms(text,stop=(mode=='stop'))
 if not ts: ts=terms(text,False)
 qq,errors=idx.parse_query_lenient(' '.join(ts),['title','text'],field_boosts={'title':title_boost,'text':1.0})
 res=searcher.search(qq,limit=limit,count=False)
 rows=[]; seen=set()
 for rank,(score,addr) in enumerate(res.hits,1):
  doc=searcher.doc(addr).to_dict(); title=doc['title'][0]; row_id=doc['row_id'][0]
  if title in seen: continue
  seen.add(title); rows.append({'title':title,'row_id':row_id,'score':score,'rank':rank})
 return rows,errors

def combine(atom_results,op,combine_method):
 # atom_results: list of hit lists. score = sum of normalized scores or RRF; intersection requires membership in all.
 maps=[]
 for hits in atom_results:
  mx=max([h['score'] for h in hits],default=1) or 1
  maps.append({h['title']:{'score':h['score']/mx,'rank':h['rank'],'raw':h['score']} for h in hits})
 if not maps: return []
 keys=set(maps[0]) if op=='and' else set()
 if op=='and':
  for m in maps[1:]: keys &= set(m)
 else:
  for m in maps: keys |= set(m)
 out=[]
 for t in keys:
  if combine_method=='rrf': score=sum(60/(60+m[t]['rank']) for m in maps if t in m)
  else: score=sum(m[t]['score'] for m in maps if t in m)
  coverage=sum(t in m for m in maps)
  out.append({'title':t,'combined_score':score,'coverage':coverage})
 out.sort(key=lambda x:(-x['combined_score'],-x['coverage'],x['title']))
 return out

def run(index_dir,split_path,out_prefix,limit=512,answer_size=32,mode='stop',combine_method='sum',title_boost=8.0):
 idx=tantivy.Index.open(index_dir); searcher=idx.searcher(); rows=[json.loads(x) for x in open(split_path,encoding='utf8')]
 preds=[]; cases=[]; parse_matches=0; t=time.time()
 for i,r in enumerate(rows):
  st=parse_query(r['query'])
  atoms=[]; parse_errors=[]
  if st['op']=='atom': atomtexts=[st['text']]; op='atom'
  else:
   atomtexts=[c['text'] for c in st['clauses']]; op=st['op']
  for a in atomtexts:
   hits,errs=retrieve_atom(idx,searcher,a,limit,mode,title_boost); atoms.append(hits); parse_errors.extend(errs)
  if op=='atom': combined=[{'title':h['title'],'combined_score':h['score'],'coverage':1} for h in atoms[0]]
  else: combined=combine(atoms,op,combine_method)
  # Explicit exclusions remove titles appearing in any exclusion atom candidate set.
  excluded=[]
  for ex in st.get('exclude',[]):
   hits,errs=retrieve_atom(idx,searcher,ex,limit,mode,title_boost); excluded.append({h['title'] for h in hits}); parse_errors.extend(errs)
  if excluded:
   bad=set().union(*excluded); combined=[x for x in combined if x['title'] not in bad]
  pred=[x['title'] for x in combined[:answer_size]]; preds.append(pred)
  true_template=r.get('metadata',{}).get('template')
  guessed=op
  expected={'_':'atom','_ or _':'or','_ or _ or _':'or','_ that are also _':'and','_ that are also both _ and _':'and','_ that are not _':'and_or_atom','_ that are also _ but not _':'and'}.get(true_template)
  if (expected==guessed) or (expected=='and_or_atom' and st.get('exclude')): parse_matches+=1
  cases.append({'i':i,'query':r['query'],'template':true_template,'parse':st,'atom_count':len(atomtexts),'gold':r['docs'],'prediction':pred,'overlap':sorted(set(r['docs'])&set(pred)),'top_combined':combined[:30],'parse_errors':parse_errors})
 m=metrics([r['docs'] for r in rows],preds); m['seconds']=time.time()-t; m['parse_shape_matches_template_count']=parse_matches; m['candidate_limit_per_atom']=limit; m['combine_method']=combine_method; m['preprocess']=mode
 result={'input':split_path,'rows':len(rows),'answer_size':answer_size,'metrics':m,'note':'explicit-syntax logic-aware lexical BM25 control; no metadata/gold at inference'}
 Path(str(out_prefix)+'.summary.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 Path(str(out_prefix)+'.rows.json').write_text(json.dumps(cases,indent=2,sort_keys=True)+'\n')
 print(json.dumps(m,sort_keys=True))

def main():
 p=argparse.ArgumentParser(); p.add_argument('index_dir'); p.add_argument('split'); p.add_argument('out_prefix'); p.add_argument('--limit',type=int,default=512); p.add_argument('--answer-size',type=int,default=32); p.add_argument('--mode',choices=['raw','stop'],default='stop'); p.add_argument('--combine',choices=['sum','rrf'],default='sum'); p.add_argument('--title-boost',type=float,default=8.0)
 a=p.parse_args(); run(a.index_dir,a.split,a.out_prefix,a.limit,a.answer_size,a.mode,a.combine,a.title_boost)
if __name__=='__main__': main()
