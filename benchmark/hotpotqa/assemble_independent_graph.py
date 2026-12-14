#!/usr/bin/env python3
"""Assemble independently generated mention edges into explicit-order adjacency and corpus artifacts."""
import argparse, glob, hashlib, json, os, pickle, time
from collections import defaultdict
import pyarrow.parquet as pq

def shafile(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--base',default='data/beir-cohere/hotpotqa-src/hotpotqa');ap.add_argument('--out',default='benchmark/benchmark-out/hotpotqa/independent');ap.add_argument('--expected-corpus-rows',type=int,default=5233329);ap.add_argument('--expected-dev-queries',type=int,default=5447);a=ap.parse_args()
 out=a.out;t0=time.perf_counter()
 with open(os.path.join(out,'tasks.pkl'),'rb') as f:tasks=pickle.load(f)
 scan=json.load(open(os.path.join(out,'scan-summary.json')))
 if scan.get('quote_mismatches') or scan.get('null_rows'):raise ValueError('scan has quote/null failures')
 parts=[]
 for t in tasks:
  stem=f"s{t['shard']:02d}-rg{t['row_group']:04d}"
  ep=os.path.join(out,'edges',stem+'.edges.pkl')
  if not os.path.exists(ep):raise FileNotFoundError(ep)
  parts.append((t['shard'],t['row_group'],ep,stem))
 parts.sort()
 fwd=defaultdict(list);rev=defaultdict(list);indeg=defaultdict(int);revlen=defaultdict(int)
 edgeinfo_path=os.path.join(out,'independent-edgeinfo.jsonl.zst')
 total=0;bad=[];seen_edges=set();sources=set();targets=set();max_fwk=-1;max_revk=-1
 import zstandard as zstd
 zctx=zstd.ZstdCompressor(level=3)
 with open(edgeinfo_path,'wb') as raw, zctx.stream_writer(raw) as ewz:
  import io
  ew=io.TextIOWrapper(ewz,encoding='utf8',write_through=True)
  for si,rgi,ep,stem in parts:
   rows=pickle.load(open(ep,'rb'))
   for row in rows:
    if len(row)!=11:bad.append({'part':stem,'error':'schema_length','row':row});continue
    src,dst,surf,s_start,s_end,va,nt,src_ord,fwk,corder,ttitle=row
    key=(src,dst)
    if key in seen_edges:
     bad.append({'part':stem,'error':'duplicate_edge','src':src,'dst':dst});continue
    seen_edges.add(key)
    expected_fwk=len(fwd[src])
    if fwk!=expected_fwk:bad.append({'part':stem,'error':'forward_key_noncontiguous','src':src,'expected':expected_fwk,'actual':fwk})
    revk=revlen[dst]
    fwd[src].append((dst,surf,s_start,s_end));rev[dst].append(src);indeg[dst]+=1;revlen[dst]+=1
    max_fwk=max(max_fwk,fwk);max_revk=max(max_revk,revk);sources.add(src);targets.add(dst)
    ew.write(json.dumps({'s':src,'d':dst,'q':surf,'a':s_start,'b':s_end,'v':va,'n':nt,'o':src_ord,'f':fwk,'r':revk,'c':corder,'t':ttitle},separators=(',',':'))+'\n')
    total+=1
   if total and total%5000000<1000000:print('edges assembled',total,round(time.perf_counter()-t0,1),flush=True)
 if bad:
  raise ValueError('edge assembly validation failed: '+json.dumps(bad[:5]))
 graph={'fwd':dict(fwd),'rev':dict(rev),'indeg':dict(indeg)}
 graph_path=os.path.join(out,'independent-edges-adj.pkl')
 with open(graph_path,'wb') as f:pickle.dump(graph,f,protocol=4)
 # Merge independently generated exact lowercase corpus.
 corpus={}
 for si,rgi,ep,stem in parts:
  lp=os.path.join(out,'rgparts',stem+'.lowered.pkl')
  d=pickle.load(open(lp,'rb'))
  corpus.update(d)
  del d
 if len(corpus)!=a.expected_corpus_rows:raise ValueError(f'lowered corpus rows {len(corpus)}; expected {a.expected_corpus_rows}')
 corpus_path=os.path.join(out,'independent-corpus-lowered.pkl')
 with open(corpus_path,'wb') as f:pickle.dump(corpus,f,protocol=4)
 # Canonical dev query order, generated without qrels.
 qp=os.path.join(a.base,'queries','dev.parquet')
 qt=pq.read_table(qp,columns=['_id','text'])
 qids=qt.column('_id').to_pylist();qtexts=qt.column('text').to_pylist()
 if len(qids)!=a.expected_dev_queries or len(set(qids))!=len(qids):raise ValueError(f'dev query count/uniqueness failure: {len(qids)} expected {a.expected_dev_queries}')
 qpath=os.path.join(out,'canonical-dev-query-order.jsonl')
 with open(qpath,'w',encoding='utf8') as qw:
  for pos,(qid,text) in enumerate(zip(qids,qtexts)):
   qw.write(json.dumps({'query_order':pos,'query_id':qid,'text':text},ensure_ascii=False,separators=(',',':'))+'\n')
 # Collection directory hardlinks for Anserini; only generated JSONL rows, no qrels/test.
 cdir=os.path.join(out,'anserini-collection')
 os.makedirs(cdir,exist_ok=True)
 for p in glob.glob(os.path.join(out,'rgparts','*.collection.jsonl')):
  dst=os.path.join(cdir,os.path.basename(p))
  if not os.path.exists(dst):os.link(p,dst)
 topics=os.path.join(out,'anserini-topics');os.makedirs(topics,exist_ok=True)
 with open(os.path.join(topics,'dev.tsv'),'w',encoding='utf8') as tw:
  for qid,text in zip(qids,qtexts):tw.write(str(qid)+'\t'+str(text).replace('\t',' ').replace('\n',' ')+'\n')
 spec={
  'schema_version':'ic006-hotpotqa-independent-generation-manifest-v1',
  'seconds':time.perf_counter()-t0,
  'no_qrels_used_in_generation':True,
  'test_accessed':False,
  'edge_count':total,'source_count':len(sources),'target_count':len(targets),'max_fwd_order_key':max_fwk,'max_rev_order_key':max_revk,
  'forward_key_contiguous_per_source':True,'reverse_key_contiguous_per_target':True,'unique_directed_src_dst_edges':total,
  'quote_validation':'generation scan required text[span_start:span_end] == surface for every edge; scan-summary mismatch count is zero; reverse entries are derived only from those validated forward edge rows',
  'lowercase_transform':'title.lower() + " " + text.lower() exactly, Unicode/Python str.lower semantics, no tokenization or normalization beyond lowercase',
  'canonical_corpus_order':'shard filename order, then parquet row-group order, then row order',
  'canonical_query_order':'dev parquet row order',
  'artifacts':{
   'edgeinfo_jsonl':{'path':edgeinfo_path,'sha256':shafile(edgeinfo_path),'bytes':os.path.getsize(edgeinfo_path)},
   'graph_adjacency_pickle':{'path':graph_path,'sha256':shafile(graph_path),'bytes':os.path.getsize(graph_path)},
   'corpus_lowered_pickle':{'path':corpus_path,'sha256':shafile(corpus_path),'bytes':os.path.getsize(corpus_path)},
   'canonical_dev_query_order_jsonl':{'path':qpath,'sha256':shafile(qpath),'bytes':os.path.getsize(qpath)},
   'anserini_topics_dev_tsv':{'path':os.path.join(topics,'dev.tsv'),'sha256':shafile(os.path.join(topics,'dev.tsv')),'bytes':os.path.getsize(os.path.join(topics,'dev.tsv'))},
  },
  'input_sha256':{
   'queries_dev_parquet':shafile(qp),
   'scan_summary':scan,
  },
  'assembly_script_sha256':shafile(__file__),
 }
 mp=os.path.join(out,'independent-generation-manifest.json');open(mp,'w').write(json.dumps(spec,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'stage':'assemble','edges':total,'sources':len(sources),'targets':len(targets),'seconds':spec['seconds'],'manifest_sha256':shafile(mp),'graph_sha256':spec['artifacts']['graph_adjacency_pickle']['sha256'],'corpus_sha256':spec['artifacts']['corpus_lowered_pickle']['sha256']},indent=2,sort_keys=True),flush=True)
if __name__=='__main__':main()
