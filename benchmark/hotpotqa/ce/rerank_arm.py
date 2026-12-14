#!/usr/bin/env python3
"""Cross-encoder re-ranking arm for HotpotQA frozen candidates.

Re-scores frozen top100 candidate pools with a cross-encoder on GPU and emits
ranking artifacts in the exact harness format (query_id, rank, doc_id, score),
scoreable by the same qrels/pytrec pipeline as every other arm. This measures
the modern re-ranked pipeline against the published first-stage numbers without
touching any frozen artifact: inputs are read-only, outputs are new files.
"""
import argparse, json, pickle, sys, time
import pyarrow.parquet as pq
import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification

def load_candidates(path):
    rows = {}
    with open(path) as f:
        for line in f:
            d = json.loads(line)
            rows.setdefault(d['query_id'], []).append((d['rank'], d['doc_id'], d['score']))
    for q in rows:
        rows[q].sort()
    return rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--queries', required=True)
    ap.add_argument('--corpus', required=True)
    ap.add_argument('--candidates', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--model', default='BAAI/bge-reranker-v2-m3')
    ap.add_argument('--revision', default='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e', help='pinned Hugging Face revision of the reranker')
    ap.add_argument('--device', choices=['auto','cuda','cpu'], default='auto', help='execution device; auto uses CUDA when available, otherwise CPU')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--batch', type=int, default=32)
    ap.add_argument('--maxlen', type=int, default=512)
    ap.add_argument('--cache', default='', help='prior rerank output artifact; reuses its CE scores for identical (query,doc) pairs')
    a = ap.parse_args()

    print('loading corpus...', flush=True)
    corpus = pickle.load(open(a.corpus, 'rb'))
    queries = {str(r['_id']): r['text'] for r in pq.read_table(a.queries).to_pylist()}
    cands = load_candidates(a.candidates)
    qids = sorted(cands.keys())
    if a.limit:
        qids = qids[:a.limit]
    cache = {}
    if a.cache:
        with open(a.cache) as cf:
            for line in cf:
                d = json.loads(line)
                cache[(d['query_id'], d['doc_id'])] = d['score']
        print(f'cache loaded: {len(cache)} scored pairs', flush=True)
    print(f'{len(qids)} queries, building pair list...', flush=True)

    pairs = []
    meta = []
    for q in qids:
        qt = queries.get(q)
        if qt is None:
            print('MISSING QUERY TEXT', q, file=sys.stderr)
            continue
        for rank, doc, score in cands[q]:
            if (q, doc) in cache:
                continue
            dt = corpus.get(doc)
            if dt is None:
                continue
            pairs.append((qt, dt))
            meta.append((q, doc))

    device = a.device
    if device == 'auto':
        device = 'cuda' if torch.cuda.is_available() else 'cpu'
    if device == 'cuda' and not torch.cuda.is_available():
        raise SystemExit('--device cuda requested but CUDA is unavailable')
    dtype = torch.float16 if device == 'cuda' else torch.float32
    print(f'{len(pairs)} pairs; loading model {a.model}@{a.revision} on {device} ({dtype})...', flush=True)
    tok = AutoTokenizer.from_pretrained(a.model, revision=a.revision)
    model = AutoModelForSequenceClassification.from_pretrained(a.model, revision=a.revision, torch_dtype=dtype).to(device).eval()

    t0 = time.time()
    scores = []
    with torch.no_grad():
        for i in range(0, len(pairs), a.batch):
            chunk = pairs[i:i+a.batch]
            enc = tok([p[0] for p in chunk], [p[1] for p in chunk], padding=True,
                      truncation=True, max_length=a.maxlen, return_tensors='pt').to(device)
            out = model(**enc).logits
            if out.shape[-1] == 1:
                sc = out.squeeze(-1)
            else:
                sc = out[:, -1] if out.shape[-1] == 2 else out[:, 0]
            scores.extend(sc.float().cpu().tolist())
            if (i // a.batch) % 50 == 0:
                done = i + len(chunk)
                rate = done / max(time.time() - t0, 1e-9)
                eta = (len(pairs) - done) / max(rate, 1e-9)
                print(f'{done}/{len(pairs)} rate {rate:.0f}/s eta {eta/60:.1f}min', flush=True)

    byq = {}
    for (q, doc), s in zip(meta, scores):
        byq.setdefault(q, []).append((doc, s))
    # merge cached scores for pairs skipped in this run
    for q in qids:
        for rank, doc, score in cands[q]:
            if (q, doc) in cache:
                byq.setdefault(q, []).append((doc, cache[(q, doc)]))

    with open(a.out, 'w') as f:
        for q in qids:
            rows = byq.get(q, [])
            rows.sort(key=lambda x: (-round(x[1], 6), x[0]))
            for rank, (doc, s) in enumerate(rows, 1):
                f.write(json.dumps({'query_id': q, 'rank': rank, 'doc_id': doc, 'score': s}) + '\n')
    print('wrote', a.out, 'elapsed', round(time.time() - t0, 1), 's', flush=True)

if __name__ == '__main__':
    main()
