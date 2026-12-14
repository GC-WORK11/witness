#!/usr/bin/env python3
"""SQL-over-facets hard-equality control for frozen witness queryparse d012bd3 plans.

Plain relational control only: positive canonical keys must all be present within at least one
positive group; any negative canonical key excludes. Residual parser words are not executable
facets and are counted/disclosed rather than silently treated as satisfied semantics.
"""
import argparse,hashlib,json,sqlite3,time
from pathlib import Path

def sha(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def load_facets(con,facets_jsonl):
 con.execute('create table documents(idx integer primary key,title text not null)')
 con.execute('create table facets(idx integer not null,key text not null,start integer not null,end integer not null,excerpt text not null)')
 con.execute('create index facet_key_idx on facets(key,idx)')
 con.execute('create index facet_doc_idx on facets(idx,key)')
 n=edges=0
 for line in open(facets_jsonl,encoding='utf8'):
  r=json.loads(line);con.execute('insert into documents values(?,?)',(r['idx'],r['title']));n+=1
  for x in r['facets']:
   con.execute('insert into facets values(?,?,?,?,?)',(r['idx'],x['key'],x['start'],x['end'],x['excerpt']));edges+=1
 con.commit();return n,edges
def group_keys(group):
 out=[]
 for c in group:
  for k in c.get('keys',[]):
   if k not in out:out.append(k)
 return out
def negative_keys(plan):
 out=[]
 for c in plan.get('negative',[]):
  for k in c.get('keys',[]):
   if k not in out:out.append(k)
 return out
def exec_one(con,plan):
 neg=negative_keys(plan);matched=[];group_stats=[];sql_count=0
 for gi,g in enumerate(plan.get('positive_groups',[])):
  keys=group_keys(g)
  residual=sorted(set(x for c in g for x in c.get('residual',[])))
  if not keys:
   group_stats.append({'group_index':gi,'keys':[],'residual':residual,'executable':False,'matched_count':0,'reason':'no canonical positive keys'})
   continue
  marks=','.join('?' for _ in keys)
  if neg:
   nm=','.join('?' for _ in neg)
   sql=f"select idx,count(distinct key) c from facets f where key in ({marks}) and not exists(select 1 from facets nf where nf.idx=f.idx and nf.key in ({nm})) group by idx having c=?"
   rows=[int(x[0]) for x in con.execute(sql,keys+neg+[len(keys)]).fetchall()]
  else:
   sql=f"select idx,count(distinct key) c from facets where key in ({marks}) group by idx having c=?"
   rows=[int(x[0]) for x in con.execute(sql,keys+[len(keys)]).fetchall()]
  sql_count+=1
  group_stats.append({'group_index':gi,'keys':keys,'residual':residual,'executable':True,'matched_count':len(rows)})
  matched.append((gi,set(rows)))
 if not matched:return {'result_idxs':[],'matched_groups':[],'group_stats':group_stats,'sql_statements':sql_count}
 union=set().union(*(s for _,s in matched))
 return {'result_idxs':sorted(union),'matched_groups':[gi for gi,s in matched if s],'group_stats':group_stats,'sql_statements':sql_count}
def evidence(con,idxs,keys):
 out={}
 if not keys:return out
 marks=','.join('?' for _ in keys)
 for idx in idxs:
  rows=con.execute(f'select key,start,end,excerpt from facets where idx=? and key in ({marks}) order by key,start,end',[idx]+keys).fetchall()
  out[str(idx)]=[{'key':x[0],'start':x[1],'end':x[2],'excerpt':x[3],'provenance':'catalog'} for x in rows]
 return out
def run(facets_jsonl,plans_jsonl,out_prefix):
 db=str(Path(str(out_prefix)+'.sqlite'));Path(db).unlink(missing_ok=True);con=sqlite3.connect(db)
 ndocs,nedges=load_facets(con,facets_jsonl)
 plans=[json.loads(x) for x in open(plans_jsonl,encoding='utf8')]
 rows=[];t=time.time();total_sql=0
 for i,p in enumerate(plans):
  ex=exec_one(con,p['plan']);total_sql+=ex['sql_statements']
  poskeys=[]
  for gi in ex['matched_groups']:
   for k in group_keys(p['plan']['positive_groups'][gi]):
    if k not in poskeys:poskeys.append(k)
  titles={int(x[0]):x[1] for x in con.execute('select idx,title from documents')}
  res=[{'idx':idx,'title':titles[idx]} for idx in ex['result_idxs']]
  rows.append({'i':i,'query':p['query'],'plan_id':p['plan_id'],'plan':p['plan'],'results':res,'result_count':len(res),'matched_groups':ex['matched_groups'],'group_stats':ex['group_stats'],'evidence':evidence(con,ex['result_idxs'],poskeys),'residual_unexecuted':sorted(set(x for g in p['plan'].get('positive_groups',[]) for c in g for x in c.get('residual',[]))),'negative_keys':negative_keys(p['plan']),'sql_statements':ex['sql_statements']})
 elapsed=(time.time()-t)*1000
 empty=sum(1 for r in rows if not r['result_count'])
 unexec=sum(1 for r in rows if any(not g['executable'] for g in r['group_stats']))
 resrows=sum(1 for r in rows if any(g['residual'] for g in r['group_stats']))
 summary={'schema_version':'ic006-sql-over-facets-smoke-v1','control':'SQL-over-facets hard equality; no graph/traversal','smoke_only':True,'not_benchmark_performance':True,'semantics':{'positive_groups':'within each group all canonical keys required; across groups union','negative':'any canonical negative key present excludes','residual':'natural-language residual words are counted/disclosed but cannot constrain pure facet-key SQL'},'input_hashes':{'facets_jsonl_sha256':sha(facets_jsonl),'plans_jsonl_sha256':sha(plans_jsonl)},'documents':ndocs,'facet_edges':nedges,'queries':len(rows),'total_sql_statements':total_sql,'execution_ms':elapsed,'empty_result_queries':empty,'queries_with_unexecutable_empty_positive_group':unexec,'queries_with_unexecuted_residual_words':resrows,'output_rows_sha256':None}
 Path(str(out_prefix)+'.rows.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
 summary['output_rows_sha256']=sha(str(out_prefix)+'.rows.json')
 Path(str(out_prefix)+'.summary.json').write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
 print(json.dumps({k:summary[k] for k in ['documents','facet_edges','queries','empty_result_queries','queries_with_unexecutable_empty_positive_group','queries_with_unexecuted_residual_words','output_rows_sha256']},sort_keys=True))
 con.close()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('facets_jsonl');ap.add_argument('plans_jsonl');ap.add_argument('out_prefix');a=ap.parse_args();run(a.facets_jsonl,a.plans_jsonl,a.out_prefix)
if __name__=='__main__':main()
