#!/usr/bin/env python3
"""Portable deterministic QUEST facet extraction.

Writes JSONL rows {idx,title,facets}. Facet set order is deterministic because
witness_engine.quest.facets now tie-breaks equal-length geographic vocabulary.
The pinned legacy export remains authoritative for benchmark execution; this
script proves regeneration and can compare semantic row equality while ignoring
legacy hash-seed-dependent facet ordering.
"""
import argparse
import hashlib
import json
import os
import sys
import zipfile
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from witness_engine.quest.facets import extract_facets  # noqa: E402


def work(chunk):
    return [
        {'idx': idx, 'title': title, 'facets': [k for k, _, _ in extract_facets(title, text)]}
        for idx, title, text in chunk
    ]


def rows_from_zip(zip_path, chunk_size=2000):
    with zipfile.ZipFile(zip_path) as z:
        with z.open('tmp/documents.jsonl') as f:
            chunk = []
            for i, line in enumerate(f):
                obj = json.loads(line)
                chunk.append((i, obj['title'], obj['text']))
                if len(chunk) >= chunk_size:
                    yield chunk
                    chunk = []
            if chunk:
                yield chunk


def sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 22), b''):
            h.update(chunk)
    return h.hexdigest()


def semantic_row_digest(row):
    body = {'idx': row['idx'], 'title': row['title'], 'facets': sorted(set(row['facets']))}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def semantic_file_digest(path):
    h = hashlib.sha256()
    n = 0
    with open(path) as f:
        for line in f:
            h.update(semantic_row_digest(json.loads(line)).encode())
            n += 1
    return h.hexdigest(), n


def compare_semantic(new_path, pinned_path):
    # zip() silently consumes and discards one extra row from the longer file at
    # EOF (pull-order artifact), collapsing unequal counts to equal — use zip_longest.
    from itertools import zip_longest
    a_count = b_count = 0
    mismatches = []
    with open(new_path) as fa, open(pinned_path) as fb:
        for line_no, (la, lb) in enumerate(zip_longest(fa, fb), 1):
            if la is not None:
                a_count += 1
            if lb is not None:
                b_count += 1
            if la is None or lb is None:
                if len(mismatches) < 20:
                    mismatches.append({'line': line_no, 'missing': 'generated' if la is None else 'pinned'})
                continue
            ra, rb = json.loads(la), json.loads(lb)
            if ra['idx'] != rb['idx'] or ra['title'] != rb['title'] or sorted(set(ra['facets'])) != sorted(set(rb['facets'])):
                if len(mismatches) < 20:
                    mismatches.append({'line': line_no, 'idx': ra.get('idx'), 'pinned_idx': rb.get('idx')})
    counts_equal = a_count == b_count
    digests_equal = semantic_file_digest(new_path)[0] == semantic_file_digest(pinned_path)[0]
    return {'rows_generated': a_count, 'rows_pinned': b_count,
            'semantic_equal': counts_equal and digests_equal and not mismatches,
            'counts_equal': counts_equal, 'ordered_digests_equal': digests_equal,
            'first_mismatches': mismatches}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--documents-zip', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--workers', type=int, default=min(16, os.cpu_count() or 1))
    ap.add_argument('--compare-pinned', default=None)
    args = ap.parse_args()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + '.tmp')
    with Pool(args.workers) as pool, open(tmp, 'w') as w:
        n = 0
        for result in pool.imap(work, rows_from_zip(args.documents_zip), chunksize=1):
            for row in result:
                w.write(json.dumps(row) + '\n')
                n += 1
    os.replace(tmp, out)
    manifest = {
        'schema_version': 'quest-facet-export-portable-v1',
        'documents_zip': str(args.documents_zip),
        'rows': n,
        'output': str(out),
        'output_sha256': sha_file(out),
        'semantic_sha256_rows_ordered': semantic_file_digest(out)[0],
    }
    if args.compare_pinned:
        manifest['pinned_sha256'] = sha_file(args.compare_pinned)
        manifest['semantic_comparison_vs_pinned'] = compare_semantic(out, args.compare_pinned)
    mpath = out.with_suffix(out.suffix + '.manifest.json')
    mpath.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
