#!/usr/bin/env python3
"""Independent HotpotQA mention-graph generation from pinned corpus parquet rows.

No qrels are read. Canonical corpus order is shard filename order 0000..0005,
then parquet row-group order, then row order. Forward keys are emitted mention-edge
positions within each source; reverse keys are assigned after assembly as the rank of
incoming edges sorted by (source canonical ordinal, forward key).
"""
import argparse, hashlib, json, os, pickle, re, sys, time
import multiprocessing as mp
import pyarrow.parquet as pq

CAPW = r"[A-Z][\w'’.\-]*"
CONN = r"(?:of|the|de|van|von|and|in|for|on|a|an|to|vs)"
PHRASE_RE = re.compile(r"(" + CAPW + r"(?:(?:\s+" + CONN + r")+\s+" + CAPW + r"|\s+" + CAPW + r"){0,7})")
STOP_SINGLE = {'I','A','An','The','In','On','At','It','He','She','His','Her','Its','Their','This','That','These','Those','As','By','For','From','With','After','Before','During','When','Where','While','However','But','And','Or','Not','No','Yes'}
JUNK = {'january','february','march','april','may','june','july','august','september','october','november','december'}

EDGE_SCHEMA = 'tuple:(src,dst,surface,span_start,span_end,via_alias,ntargets,src_ord,fwd_order_key,candidate_order,target_title)'

def shafile(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<22),b''): h.update(b)
    return h.hexdigest()

def strip_parens(title):
    m = re.match(r'^(.*?)\s*\(([^)]*)\)\s*$', title)
    return m.group(1).strip() if m else None

def corpus_paths(base):
    paths=sorted(os.path.join(base,'corpus',x) for x in os.listdir(os.path.join(base,'corpus')) if x.endswith('.parquet'))
    if len(paths)!=6: raise ValueError(f'expected 6 corpus shards, got {len(paths)}')
    return paths

def build_title_map(base,outdir,expected_rows=5233329):
    t0=time.perf_counter();paths=corpus_paths(base)
    rows=[];order_path=os.path.join(outdir,'canonical-corpus-title-order.jsonl')
    order_sha=hashlib.sha256();global_ord=0;rg_tasks=[]
    with open(order_path,'w',encoding='utf8') as ow:
        for si,p in enumerate(paths):
            pf=pq.ParquetFile(p)
            base_ord=global_ord
            for rgi in range(pf.metadata.num_row_groups):
                tab=pf.read_row_group(rgi,columns=['_id','title'])
                ids=tab.column('_id').to_pylist();titles=tab.column('title').to_pylist()
                rg_tasks.append({'shard':si,'shard_path':p,'row_group':rgi,'global_start':global_ord,'rows':len(ids)})
                for docid,title in zip(ids,titles):
                    if not isinstance(docid,str) or not isinstance(title,str):
                        raise ValueError(f'null/non-string id/title at corpus ordinal {global_ord}')
                    rows.append((docid,title))
                    line=json.dumps([docid,title],ensure_ascii=False,separators=(',',':'))+'\n'
                    ow.write(line);order_sha.update(line.encode('utf8'))
                    global_ord+=1
            if global_ord-base_ord!=pf.metadata.num_rows: raise AssertionError('row count mismatch')
    if len(rows)!=expected_rows: raise ValueError(f'unexpected corpus rows {len(rows)}; expected {expected_rows}')
    if len({x[0] for x in rows})!=len(rows): raise ValueError('duplicate corpus ids')
    tm={}
    for tid,title in rows:
        tm.setdefault(title.lower(),[]).append((tid,title,0))
    for tid,title in rows:
        stripped=strip_parens(title)
        if stripped and len(stripped)>=3:
            key=stripped.lower()
            if key not in tm or all(t[1]!=stripped for t in tm[key]):
                tm.setdefault(key,[]).append((tid,title,1))
    out={
      'schema_version':'ic006-hotpotqa-independent-title-map-v1',
      'canonical_order':'corpus shard filename order, then parquet row-group order, then row order',
      'rows':rows,'title_map':tm,
    }
    pkl_path=os.path.join(outdir,'canonical-title-map.pkl')
    with open(pkl_path,'wb') as f: pickle.dump(out,f,protocol=4)
    man={
      'schema_version':'ic006-hotpotqa-independent-title-manifest-v1',
      'corpus_rows':len(rows),'unique_ids':len(rows),'title_phrase_keys':len(tm),
      'canonical_order_hash_stream_sha256':order_sha.hexdigest(),
      'canonical_corpus_title_order_jsonl_sha256':shafile(order_path),
      'canonical_title_map_pickle_sha256':shafile(pkl_path),
      'row_groups':len(rg_tasks),'seconds':time.perf_counter()-t0,
      'corpus_parquet_sha256':{os.path.basename(p):shafile(p) for p in paths},
    }
    with open(os.path.join(outdir,'tasks.pkl'),'wb') as f: pickle.dump(rg_tasks,f,protocol=4)
    mpth=os.path.join(outdir,'title-manifest.json');open(mpth,'w').write(json.dumps(man,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'stage':'title-map','rows':len(rows),'keys':len(tm),'seconds':man['seconds'],'manifest_sha256':shafile(mpth)},sort_keys=True),flush=True)
    return pkl_path

_TITLE_MAP=None
def init_worker(tm_obj):
    global _TITLE_MAP
    _TITLE_MAP=tm_obj

def process_task(args):
    task,outdir,tm_path=args
    if _TITLE_MAP is None:
        with open(tm_path,'rb') as f: init_worker(pickle.load(f)['title_map'])
    p=task['shard_path'];si=task['shard'];rgi=task['row_group'];g0=task['global_start']
    pf=pq.ParquetFile(p)
    tab=pf.read_row_group(rgi,columns=['_id','title','text'])
    ids=tab.column('_id').to_pylist();titles=tab.column('title').to_pylist();texts=tab.column('text').to_pylist()
    edges=[];lowered={};quote_bad=[];nulls=[]
    cpart=os.path.join(outdir,'rgparts',f's{si:02d}-rg{rgi:04d}.collection.jsonl')
    with open(cpart,'w',encoding='utf8') as cw:
        for i,(src,title,text) in enumerate(zip(ids,titles,texts)):
            if not isinstance(src,str) or not isinstance(title,str) or not isinstance(text,str):
                nulls.append({'ordinal':g0+i,'id':str(src),'title_null':not isinstance(title,str),'text_null':not isinstance(text,str)})
                continue
            src_ord=g0+i
            cw.write(json.dumps({'id':src,'contents':text,'title':title},separators=(',',':'))+'\n')
            lowered[src]=title.lower()+' '+text.lower()
            seen=set();fwk=0
            for mt in PHRASE_RE.finditer(text):
                phr=mt.group(1).strip().rstrip('.,;:')
                if len(phr)<3 or phr in STOP_SINGLE or phr.lower() in JUNK: continue
                rows=_TITLE_MAP.get(phr.lower())
                if not rows: continue
                ntargets=len({r[0] for r in rows})
                s=mt.start(1);e=s+len(phr)
                if text[s:e]!=phr: quote_bad.append({'src':src,'surface':phr,'span_start':s,'span_end':e})
                for corder,(tid,ttitle,via_alias) in enumerate(rows[:6]):
                    if tid==src or tid in seen: continue
                    seen.add(tid)
                    edges.append((src,tid,phr,s,e,via_alias,ntargets,src_ord,fwk,corder,ttitle))
                    fwk+=1
    stem=f's{si:02d}-rg{rgi:04d}'
    ep=os.path.join(outdir,'edges',stem+'.edges.pkl')
    lp=os.path.join(outdir,'rgparts',stem+'.lowered.pkl')
    with open(ep,'wb') as f: pickle.dump(edges,f,protocol=4)
    with open(lp,'wb') as f: pickle.dump(lowered,f,protocol=4)
    st={'shard':si,'row_group':rgi,'global_start':g0,'rows':len(ids),'edges':len(edges),'quote_mismatches':len(quote_bad),'null_rows':len(nulls),'quote_bad_first5':quote_bad[:5],'null_rows_first5':nulls[:5]}
    sp=os.path.join(outdir,'rgparts',stem+'.stats.json');open(sp,'w').write(json.dumps(st,sort_keys=True)+'\n')
    return st

def run_scan(base,outdir,tm_path,workers):
    t0=time.perf_counter()
    with open(os.path.join(outdir,'tasks.pkl'),'rb') as f: tasks=pickle.load(f)
    with open(tm_path,'rb') as f: tm_obj=pickle.load(f)['title_map']
    args=[(t,outdir,tm_path) for t in tasks]
    ctx=mp.get_context('fork')
    total_edges=total_rows=quote_bad=null_rows=0;done=0
    with ctx.Pool(workers,initializer=init_worker,initargs=(tm_obj,)) as pool:
        for st in pool.imap_unordered(process_task,args,chunksize=1):
            done+=1;total_edges+=st['edges'];total_rows+=st['rows'];quote_bad+=st['quote_mismatches'];null_rows+=st['null_rows']
            if done%50==0 or done==len(tasks): print('scan',done,'/',len(tasks),'edges',total_edges,'elapsed',round(time.perf_counter()-t0,1),flush=True)
    man={'schema_version':'ic006-hotpotqa-independent-scan-summary-v1','row_groups_done':done,'rows':total_rows,'edges':total_edges,'quote_mismatches':quote_bad,'null_rows':null_rows,'seconds':time.perf_counter()-t0}
    mpth=os.path.join(outdir,'scan-summary.json');open(mpth,'w').write(json.dumps(man,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'stage':'scan','rows':total_rows,'edges':total_edges,'seconds':man['seconds'],'quote_mismatches':quote_bad,'null_rows':null_rows},sort_keys=True),flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--base',default='data/beir-cohere/hotpotqa-src/hotpotqa');ap.add_argument('--out',default='benchmark/benchmark-out/hotpotqa/independent');ap.add_argument('--workers',type=int,default=24);ap.add_argument('--skip-title',action='store_true');ap.add_argument('--expected-corpus-rows',type=int,default=5233329);a=ap.parse_args()
    os.makedirs(a.out,exist_ok=True)
    for d in ('edges','rgparts','manifests'):os.makedirs(os.path.join(a.out,d),exist_ok=True)
    tm_path=os.path.join(a.out,'canonical-title-map.pkl')
    if not a.skip_title or not os.path.exists(tm_path): tm_path=build_title_map(a.base,a.out,a.expected_corpus_rows)
    run_scan(a.base,a.out,tm_path,a.workers)
if __name__=='__main__':main()
