#!/usr/bin/env python3
"""Synthetic fail-closed smoke tests for HotpotQA scoring/serialization. Uses no benchmark rows."""
import json,tempfile,pathlib,sys,subprocess,os
import pyarrow as pa,pyarrow.parquet as pq
sys.path.insert(0,str(pathlib.Path(__file__).parent))
import score as scorer

HERE=pathlib.Path(__file__).parent

def write_qrels(path,rows):
 pq.write_table(pa.table({'query_id':[x[0] for x in rows],'corpus_id':[x[1] for x in rows],'score':[x[2] for x in rows]}),path)
def ranking_rows(q,docs,tie=False):
 out=[]
 for rank,d in enumerate(docs,1):
  if tie and rank in (10,11):s=0.5
  else:s=float(101-rank)
  out.append({'query_id':q,'rank':rank,'doc_id':d,'score':s})
 return out
def write_ranking(path,rows):
 path.write_text(''.join(json.dumps(r,separators=(',',':'))+'\n' for r in rows))
def run_cmd(args):
 return subprocess.run(args,text=True,capture_output=True)
def main():
 with tempfile.TemporaryDirectory() as td:
  root=pathlib.Path(td)
  qrels=[('q1','a',1),('q1','b',1),('q2','c',1),('q2','d',1)]
  qp=root/'qrels.parquet';write_qrels(qp,qrels)
  docs1=['a']+[f'x1_{i}' for i in range(2,10)]+['b','c_boundary']+[f'x1_{i}' for i in range(12,101)]
  docs1=docs1[:100]
  docs2=['z2','c','y2','d']+[f'x2_{i}' for i in range(5,101)]
  docs2=docs2[:100]
  rows1=ranking_rows('q1',docs1,tie=True)
  for r in rows1[11:]:r['score']=0.4-r['rank']*1e-5
  rows=rows1+ranking_rows('q2',docs2)
  rp=root/'ranking.jsonl';write_ranking(rp,rows)
  out=root/'metrics.json'
  ok=run_cmd([sys.executable,str(HERE/'score.py'),'--qrels',str(qp),'--ranking',str(rp),'--label','synthetic','--out',str(out),'--boots','10'])
  assert ok.returncode==0,ok.stderr
  pyout=root/'pytrec.json'
  okpy=run_cmd([sys.executable,str(HERE/'score_pytrec.py'),'--qrels',str(qp),'--ranking',str(rp),'--out',str(pyout)])
  assert okpy.returncode==0,okpy.stderr
  custom=json.load(open(out));official=json.load(open(pyout))
  cm=custom['arms'][0]['metrics_fraction'];pm=official['means']
  assert abs(cm['ndcg10']-pm['ndcg_cut_10'])<1e-12,(cm,pm)
  assert abs(cm['recall10']-pm['recall_10'])<1e-12,(cm,pm)
  # Exact tie crossing rank 10: lexical tie ordering puts gold b before c_boundary, so b is included at 10.
  qrelsmap=scorer.load_qrels(str(qp));ranking,_=scorer.load_ranking(str(rp),expected_qids=qrelsmap.keys())
  per={x['query_id']:x for x in scorer.per_query(qrelsmap,ranking)}
  assert per['q1']['recall10']==1.0 and per['q1']['recall100']==1.0
  # Dropped query is fatal in both entry points.
  dropped=root/'dropped.jsonl';write_ranking(dropped,rows[:100])
  for script in ('score.py','score_pytrec.py'):
   args=[sys.executable,str(HERE/script),'--qrels',str(qp),'--ranking',str(dropped)]
   if script=='score.py':args += ['--label','bad','--out',str(root/'x.json'),'--boots','1']
   r=run_cmd(args);assert r.returncode==2 and 'ranking_missing_query' in r.stderr,(script,r.returncode,r.stderr)
  # Duplicate gold pair is fatal in both entry points.
  qpdup=root/'qrels-dup.parquet';write_qrels(qpdup,qrels+[('q2','c',1)])
  for script in ('score.py','score_pytrec.py'):
   args=[sys.executable,str(HERE/script),'--qrels',str(qpdup),'--ranking',str(rp)]
   if script=='score.py':args += ['--label','bad','--out',str(root/'x.json'),'--boots','1']
   r=run_cmd(args);assert r.returncode==2 and 'qrels_duplicate_pair' in r.stderr,(script,r.returncode,r.stderr)
  # Nonmonotone score order is fatal.
  badrows=json.loads(json.dumps(rows));badrows[1]['score']=200.0
  bp=root/'badorder.jsonl';write_ranking(bp,badrows)
  for script in ('score.py','score_pytrec.py'):
   args=[sys.executable,str(HERE/script),'--qrels',str(qp),'--ranking',str(bp)]
   if script=='score.py':args += ['--label','bad','--out',str(root/'x.json'),'--boots','1']
   r=run_cmd(args);assert r.returncode==2 and 'ranking_score_increases' in r.stderr,(script,r.returncode,r.stderr)
  # Duplicate ranked document and non-finite score are fatal.
  duprows=json.loads(json.dumps(rows));duprows[1]['doc_id']='a'
  dp=root/'duprank.jsonl';write_ranking(dp,duprows)
  r=run_cmd([sys.executable,str(HERE/'score_pytrec.py'),'--qrels',str(qp),'--ranking',str(dp)])
  assert r.returncode==2 and 'ranking_duplicate_doc' in r.stderr,(r.returncode,r.stderr)
  nanrows=json.loads(json.dumps(rows));nanrows[0]['score']=float('nan')
  np_=root/'nan.jsonl';write_ranking(np_,nanrows)
  r=run_cmd([sys.executable,str(HERE/'score_pytrec.py'),'--qrels',str(qp),'--ranking',str(np_)])
  assert r.returncode==2 and 'ranking_nonfinite_or_bad_score' in r.stderr,(r.returncode,r.stderr)
  # Reversed exact-tie order is fatal.
  badtie=json.loads(json.dumps(rows));badtie[9]['doc_id']='c_boundary';badtie[10]['doc_id']='b'
  tp=root/'badtie.jsonl';write_ranking(tp,badtie)
  r=run_cmd([sys.executable,str(HERE/'score_pytrec.py'),'--qrels',str(qp),'--ranking',str(tp)])
  assert r.returncode==2 and 'ranking_bad_exact_tie_order' in r.stderr,(r.returncode,r.stderr)
  print(json.dumps({'ok':True,'smoke':'synthetic validation, pytrec parity, dropped-query, duplicate-qrel/rank-doc, nonfinite, bad-order, and boundary-tie tests passed'},sort_keys=True))
if __name__=='__main__':main()
