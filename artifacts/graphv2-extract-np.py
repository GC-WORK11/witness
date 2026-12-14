"""Extract normalized noun-phrase sets for passages. Multiprocess, batched spaCy.
Usage: extract_np.py corpus.pkl ids.txt out.jsonl
Writes {"id":..., "nps":[...]} per line."""
import sys, pickle, json
import spacy
from multiprocessing import Pool
from nputil import norm_np

def worker(args):
    chunk = args
    nlp = spacy.load('en_core_web_sm', disable=['ner', 'lemmatizer', 'textcat'])
    out = []
    for pid, text in chunk:
        doc = nlp(text[:4000])
        nps = sorted({norm_np(c.text) for c in doc.noun_chunks if len(norm_np(c.text)) >= 2})
        out.append({'id': pid, 'nps': nps})
    return out

def main():
    corpus_pkl, ids_file, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    corpus = pickle.load(open(corpus_pkl, 'rb'))
    ids = [l.strip() for l in open(ids_file) if l.strip()]
    items = [(i, corpus[i]) for i in ids if i in corpus]
    print(f'{len(items)} passages to extract', flush=True)
    B = 2000
    chunks = [items[i:i+B] for i in range(0, len(items), B)]
    done = 0
    with open(out_path, 'w') as f, Pool(28) as p:
        for res in p.imap_unordered(worker, chunks):
            for r in res:
                f.write(json.dumps(r) + '\n')
            done += len(res)
            print(f'{done}/{len(items)}', flush=True)
    print('wrote', out_path, flush=True)

if __name__ == '__main__':
    main()
