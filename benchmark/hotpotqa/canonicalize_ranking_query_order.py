#!/usr/bin/env python3
"""Canonicalize top-k ranking JSONL byte order for artifact comparison.

The dense retriever emits queries in source-parquet row order. Frozen ranking artifacts are
canonical byte artifacts sorted lexically by query_id, with within-query rank order preserved.
This script performs exactly that canonicalization and validates contiguous unique query groups,
rank contiguity from 1, unique doc_ids inside each query, finite nonincreasing scores, and the
lexical doc-id tie order already present in the input rows.
"""
import argparse, hashlib, json, math, time


def shafile(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', required=True)
    ap.add_argument('--output', required=True)
    ap.add_argument('--meta', required=True)
    args = ap.parse_args()
    t0 = time.perf_counter()
    rows_by_q = {}
    errors = []
    total = 0
    with open(args.input, encoding='utf8') as f:
        for lineno, line in enumerate(f, 1):
            try:
                row = json.loads(line)
                q = row['query_id']
                if not isinstance(q, str):
                    raise ValueError('query_id not string')
                rows_by_q.setdefault(q, []).append((lineno, line))
                total += 1
            except Exception as e:
                errors.append({'lineno': lineno, 'error': 'parse:' + str(e)})
                if len(errors) >= 20:
                    break
    if errors:
        raise SystemExit(json.dumps({'ok': False, 'errors': errors}, indent=2))
    written = 0
    query_count = 0
    rank_count_distribution = {}
    with open(args.output, 'w', encoding='utf8') as out:
        for q in sorted(rows_by_q):
            rows = rows_by_q[q]
            query_count += 1
            rank_count_distribution[len(rows)] = rank_count_distribution.get(len(rows), 0) + 1
            seen_docs = set()
            prev_score = None
            prev_doc = None
            for expected_rank, (lineno, line) in enumerate(rows, 1):
                row = json.loads(line)
                if row.get('rank') != expected_rank:
                    errors.append({'query_id': q, 'lineno': lineno, 'error': 'noncontiguous_rank'})
                doc = row.get('doc_id')
                score = row.get('score')
                if doc in seen_docs:
                    errors.append({'query_id': q, 'lineno': lineno, 'error': 'duplicate_doc'})
                seen_docs.add(doc)
                if not isinstance(score, (int, float)) or isinstance(score, bool) or not math.isfinite(score):
                    errors.append({'query_id': q, 'lineno': lineno, 'error': 'nonfinite_or_nonnumeric_score'})
                else:
                    score = float(score)
                    if prev_score is not None:
                        if score > prev_score:
                            errors.append({'query_id': q, 'lineno': lineno, 'error': 'score_increases_with_rank'})
                        elif score == prev_score and str(doc) < str(prev_doc):
                            errors.append({'query_id': q, 'lineno': lineno, 'error': 'lexical_tie_order_violation'})
                    prev_score = score
                    prev_doc = doc
                out.write(line)
                written += 1
            if len(errors) >= 20:
                break
    meta = {
        'schema_version': 'ic006-ranking-query-order-canonicalization-v1',
        'ok': not errors,
        'input': args.input,
        'input_sha256': shafile(args.input),
        'output': args.output,
        'output_sha256': shafile(args.output),
        'queries': query_count,
        'input_rows': total,
        'output_rows': written,
        'rank_count_distribution': rank_count_distribution,
        'ordering': 'query_id ascending Python string order; within-query input row order preserved and validated as contiguous rank order',
        'seconds': time.perf_counter() - t0,
        'errors': errors[:20],
    }
    with open(args.meta, 'w') as f:
        f.write(json.dumps(meta, indent=2, sort_keys=True) + '\n')
    print(json.dumps({'ok': not errors, 'queries': query_count, 'rows': written, 'output_sha256': meta['output_sha256'], 'meta': args.meta}, indent=2, sort_keys=True))
    return 0 if not errors else 2


if __name__ == '__main__':
    raise SystemExit(main())
