#!/usr/bin/env python3
"""Derive the exact QUEST canonical-endpoint collision case from a facet export."""
import argparse
import collections
import hashlib
import json
from pathlib import Path

from selfgraph.ids import entity_id


def sha_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--export', required=True)
    ap.add_argument('--out-prefix', required=True)
    args = ap.parse_args()
    docs = []
    raw_edges = 0
    canonical_edges = 0
    lost = 0
    for line in open(args.export, encoding='utf-8'):
        row = json.loads(line)
        keys = row['facets']
        raw_edges += len(keys)
        canonical_edges += len({entity_id('Facet', k) for k in keys})
        groups = collections.defaultdict(list)
        for key in keys:
            groups[entity_id('Facet', key)].append(key)
        collisions = {fid: sorted(set(ks)) for fid, ks in groups.items() if len(set(ks)) > 1}
        if collisions:
            row_lost = len(keys) - len(groups)
            lost += row_lost
            docs.append({'idx': row['idx'], 'lost_edges': row_lost,
                         'collisions': [{'endpoint_id': fid, 'raw_keys': ks} for fid, ks in sorted(collisions.items())]})
    rec = {
        'schema_version': 'quest-canonical-collision-case-v1',
        'export_sha256': sha_file(args.export),
        'docs_affected': len(docs),
        'lost_edges': lost,
        'raw_edges_all_rows': raw_edges,
        'canonical_endpoint_edges_all_rows': canonical_edges,
        'docs': docs,
    }
    prefix = Path(args.out_prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    case_path = prefix.with_suffix('.collision-case.json')
    idx_path = prefix.with_suffix('.idx.json')
    case_path.write_text(json.dumps(rec, indent=2, sort_keys=True) + '\n')
    idx_path.write_text(json.dumps([d['idx'] for d in docs], separators=(',', ':')) + '\n')
    print(json.dumps({'case': str(case_path), 'idx': str(idx_path), 'docs_affected': len(docs), 'lost_edges': lost,
                      'raw_edges_all_rows': raw_edges, 'canonical_endpoint_edges_all_rows': canonical_edges}, sort_keys=True))


if __name__ == '__main__':
    main()
