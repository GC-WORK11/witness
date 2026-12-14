"""Shared MuSiQue untouched-cohort validation and corpus utilities.

Validation/development split only. Test inputs are never read by this module.
"""
import hashlib,json,re
from pathlib import Path

import numpy as np

NQUERIES=2417
EXPECTED={
 'official_dev_jsonl':'15fa63794d18a94ce12411aca6e2327e65b6e83b0b1490efab3f1962e48abf3b',
 'processed_dev_jsonl':'98b38ef2d3590bef7f1bdc480c96679d76f0b317d3cea2092e53cd869ea9ed45',
 'eval_passages':'d755bbb3c1c09f4102b20bf3e2ad90902101001d1832c7f582a56e9b102dfeee',
 'eval_dense':'96800aa64203050d41b6effd8366ff59d4d95c6dd96e9fab3895aadbb171649c',
 'eval_content_dense':'22f6b4edb1e5955b0db5546a6a26236c985aa3184258e7c7ee90cc676de8ed6b',
 'index_faiss':'b5aa97d04d7b4506dea449b174867d9489522e5e4a8dd49c29f154884bb6d89e',
 'index_meta_faiss':'11098711b1638b1143a413939dbf8cb593df867e4554a6a2d8069ba036334e85',
}

def sha256_file(path):
 h=hashlib.sha256()
 with open(path,'rb') as f:
  for b in iter(lambda:f.read(1<<22),b''):h.update(b)
 return h.hexdigest()

def sha256_text(s):return hashlib.sha256(s.encode('utf8')).hexdigest()
def content_id(title,text):return sha256_text(title+'\n'+text)
def query_order_key(question):return sha256_text(question)

def load_jsonl(path):return [json.loads(x) for x in open(path,encoding='utf8')]

def verify_input_hashes(paths):
 errors=[];got={}
 for key,path in paths.items():
  if not Path(path).exists():errors.append(f'missing {key}: {path}');continue
  digest=sha256_file(path);got[key]=digest
  if digest!=EXPECTED[key]:errors.append(f'{key} sha256 {digest} != pinned {EXPECTED[key]}')
 return {'errors':errors,'sha256':got}

def load_and_validate(input_dir,official_jsonl):
 input_dir=Path(input_dir)
 paths={
  'official_dev_jsonl':official_jsonl,
  'processed_dev_jsonl':input_dir/'musique_dev_processed.jsonl',
  'eval_passages':input_dir/'eval_passages.jsonl',
  'eval_dense':input_dir/'eval_dense.npy',
  'eval_content_dense':input_dir/'eval_content_dense.npy',
  'index_faiss':input_dir/'index.faiss',
  'index_meta_faiss':input_dir/'index_meta.faiss',
 }
 receipt=verify_input_hashes(paths)
 if receipt['errors']:raise ValueError('; '.join(receipt['errors']))
 official=load_jsonl(official_jsonl);processed=load_jsonl(paths['processed_dev_jsonl']);passages=load_jsonl(paths['eval_passages'])
 errors=[]
 if len(official)!=NQUERIES or len(processed)!=NQUERIES:errors.append(f'question count mismatch official={len(official)} processed={len(processed)}')
 if len(passages)!=21100:errors.append(f'passage count {len(passages)} != 21100')
 for i,p in enumerate(passages):
  if p.get('id')!=i:errors.append(f'passage row id convention failure at {i}: {p.get("id")}');break
 for i,(o,t) in enumerate(zip(official,processed)):
  if o['id']!=t['id'] or o['question']!=t['question'] or o['answer']!=t['answer'] or o.get('answer_aliases',[])!=t.get('answer_aliases',[]):errors.append(f'official/processed core mismatch row {i}');break
  if len(o['paragraphs'])!=len(t['ctxs']):errors.append(f'ctx count mismatch row {i}');break
 # Validate every question-context row against both exact mirror equality and the idx-2417 passage convention.
 ctx_total=0;ctx_exact=0;ctx_passage_exact=0
 content_to_passage={}
 for j,p in enumerate(passages):content_to_passage[(p['title'],p['text'])]=j
 for qi,(o,t) in enumerate(zip(official,processed)):
  for pi,(op,tc) in enumerate(zip(o['paragraphs'],t['ctxs'])):
   ctx_total+=1
   if op['title']==tc['title'] and op['paragraph_text']==tc['text']:ctx_exact+=1
   pj=int(tc['idx'])-NQUERIES
   ok=0<=pj<len(passages) and passages[pj]['title']==op['title'] and passages[pj]['text']==op['paragraph_text']
   if ok:ctx_passage_exact+=1
   else:errors.append(f'ctx passage alignment failure q{qi} p{pi} ctx_idx={tc.get("idx")}')
   if len(errors)>=5:break
  if len(errors)>=5:break
 dense=np.load(paths['eval_dense']);content_dense=np.load(paths['eval_content_dense'])
 if dense.shape!=(NQUERIES+len(passages),1024):errors.append(f'eval_dense shape {dense.shape}')
 if content_dense.shape!=(len(passages),1024):errors.append(f'eval_content_dense shape {content_dense.shape}')
 if not errors:
  maxdiff=float(np.max(np.abs(dense[NQUERIES:].astype(np.float64)-content_dense.astype(np.float64))))
  if maxdiff!=0.0:errors.append(f'eval_dense passage suffix differs from eval_content_dense maxabs={maxdiff}')
 else:maxdiff=None
 # Canonical content-id corpus.
 rows=[];seen=set()
 for j,p in enumerate(passages):
  cid=content_id(p['title'],p['text'])
  if cid in seen:errors.append(f'content-id collision at passage row {j}')
  seen.add(cid);rows.append({'passage_index':j,'content_id':cid,'title':p['title'],'text':p['text']})
 order=sorted(range(len(rows)),key=lambda j:rows[j]['content_id'])
 canonical=[rows[j] for j in order]
 canon_pos={r['content_id']:i for i,r in enumerate(canonical)}
 vectors=content_dense[order].astype(np.float32, copy=True)
 # Exact support mapping.
 qrels={};support_refs=0;title_unique_refs=0;ambiguous_title=0;ambiguous_title_unique=0;duplicate_exact_within_query=0
 for qi,(o,t) in enumerate(zip(official,processed)):
  ids=[];titlekeys=[]
  for hop in o['question_decomposition']:
   pi=int(hop['paragraph_support_idx']);op=o['paragraphs'][pi];tc=t['ctxs'][pi]
   pj=int(tc['idx'])-NQUERIES
   if not (op['title']==tc['title']==passages[pj]['title'] and op['paragraph_text']==tc['text']==passages[pj]['text']):errors.append(f'support passage identity failure q{qi} hop {hop.get("id")}')
   ids.append(content_id(op['title'],op['paragraph_text']));titlekeys.append(op['title'])
  support_refs+=len(ids);title_unique_refs+=len(set(titlekeys))
  context_title_counts={}
  for op in o['paragraphs']:context_title_counts[op['title']]=context_title_counts.get(op['title'],0)+1
  ambiguous_title+=sum(1 for x in titlekeys if context_title_counts.get(x,0)>1)
  ambiguous_title_unique+=sum(1 for x in set(titlekeys) if context_title_counts.get(x,0)>1)
  if len(set(ids))!=len(ids):duplicate_exact_within_query+=len(ids)-len(set(ids))
  qrels[o['id']]=set(ids)
 receipt.update({
  'nqueries':NQUERIES,'passages':len(passages),'ctx_rows':ctx_total,'ctx_exact_title_text':ctx_exact,'ctx_passage_identity_exact':ctx_passage_exact,
  'eval_dense_suffix_maxabs_diff':maxdiff,'support_refs':support_refs,'title_unique_support_refs':title_unique_refs,'ambiguous_title_support_refs':ambiguous_title,'ambiguous_title_unique_support_refs':ambiguous_title_unique,
  'duplicate_exact_support_within_query_total':duplicate_exact_within_query,'content_ids_unique':len(seen),
  'errors':errors,'valid':not errors,
 })
 if errors:raise ValueError('; '.join(errors[:8]))
 return {'official':official,'processed':processed,'passages':passages,'canonical':canonical,'canon_pos':canon_pos,'vectors':vectors,'query_vectors':dense[:NQUERIES].astype(np.float32,copy=True),'qrels':qrels,'receipt':receipt}

def load_corpus_vectors(input_dir):
 """Load only corpus passages/vectors for ranking; no official gold rows or qrels."""
 input_dir=Path(input_dir)
 paths={
  'processed_dev_jsonl':input_dir/'musique_dev_processed.jsonl',
  'eval_passages':input_dir/'eval_passages.jsonl',
  'eval_dense':input_dir/'eval_dense.npy',
  'eval_content_dense':input_dir/'eval_content_dense.npy',
  'index_faiss':input_dir/'index.faiss',
  'index_meta_faiss':input_dir/'index_meta.faiss',
 }
 errors=[];digests={}
 for key,path in paths.items():
  digest=sha256_file(path);digests[key]=digest
  if digest!=EXPECTED[key]:errors.append(f'{key} sha256 {digest} != pinned {EXPECTED[key]}')
 passages=load_jsonl(paths['eval_passages'])
 if len(passages)!=21100:errors.append(f'passage count {len(passages)} != 21100')
 for i,p in enumerate(passages):
  if p.get('id')!=i:errors.append(f'passage row id convention failure at {i}');break
 dense=np.load(paths['eval_dense']);content_dense=np.load(paths['eval_content_dense'])
 if dense.shape!=(NQUERIES+len(passages),1024):errors.append(f'eval_dense shape {dense.shape}')
 if content_dense.shape!=(len(passages),1024):errors.append(f'eval_content_dense shape {content_dense.shape}')
 maxdiff=None
 if not errors:
  maxdiff=float(np.max(np.abs(dense[NQUERIES:].astype(np.float64)-content_dense.astype(np.float64))))
  if maxdiff!=0.0:errors.append(f'eval_dense passage suffix differs maxabs={maxdiff}')
 rows=[];seen=set()
 for j,p in enumerate(passages):
  cid=content_id(p['title'],p['text'])
  if cid in seen:errors.append(f'content-id collision at passage row {j}')
  seen.add(cid);rows.append({'passage_index':j,'content_id':cid,'title':p['title'],'text':p['text']})
 order=sorted(range(len(rows)),key=lambda j:rows[j]['content_id'])
 canonical=[rows[j] for j in order]
 receipt={'sha256':digests,'passages':len(passages),'eval_dense_suffix_maxabs_diff':maxdiff,'content_ids_unique':len(seen),'errors':errors,'valid':not errors,'gold_read':False,'qrels_read':False}
 if errors:raise ValueError('; '.join(errors))
 return {'passages':passages,'canonical':canonical,'canon_pos':{r['content_id']:i for i,r in enumerate(canonical)},'vectors':content_dense[order].astype(np.float32,copy=True),'query_vectors':dense[:NQUERIES].astype(np.float32,copy=True),'receipt':receipt}

# Exact HotpotQA lexical/mention lineage.
HOTPOT_STOP=set('the a an and or of in on for to is was were are be been by with as at from that this these those it its his her their our your my we you they he she i what which who whom whose when where why how did do does can could should would may might will shall not no'.split())
def content_terms(q):return [w for w in re.findall(r"[a-z0-9']+",q.lower()) if w not in HOTPOT_STOP and len(w)>2]
def cov(terms,lowtext):return {t for t in terms if t in lowtext}

CAPW=r"[A-Z][\w'’.\-]*"
CONN=r"(?:of|the|de|van|von|and|in|for|on|a|an|to|vs)"
PHRASE_RE=re.compile(r"("+CAPW+r"(?:(?:\s+"+CONN+r")+\s+"+CAPW+r"|\s+"+CAPW+r"){0,7})")
STOP_SINGLE={'I','A','An','The','In','On','At','It','He','She','His','Her','Its','Their','This','That','These','Those','As','By','For','From','With','After','Before','During','When','Where','While','However','But','And','Or','Not','No','Yes'}
JUNK={'january','february','march','april','may','june','july','august','september','october','november','december'}

def strip_parens(title):
 m=re.match(r'^(.*?)\s*\(([^)]*)\)\s*$',title)
 return m.group(1).strip() if m else None

def write_jsonl(path,rows):
 with open(path,'w',encoding='utf8') as f:
  for r in rows:f.write(json.dumps(r,ensure_ascii=False,separators=(',',':'),sort_keys=True)+'\n')
