#!/usr/bin/env python3
"""Validate canonical-vs-lossless QUEST collision-case verification artifacts."""
import argparse
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--case', required=True)
    ap.add_argument('--canonical', required=True)
    ap.add_argument('--lossless', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    case = json.load(open(args.case))
    canonical = json.load(open(args.canonical))
    lossless = json.load(open(args.lossless))
    expected_loss = case['lost_edges']
    errors = []
    if case['docs_affected'] != canonical['docs_checked'] or case['docs_affected'] != lossless['docs_checked']:
        errors.append('collision-case doc count mismatch')
    if canonical['canonical_edges_checked'] != canonical['raw_facet_edges_expected'] - expected_loss:
        errors.append('canonical endpoint edge loss is not exactly the derived collision deficit')
    if lossless['canonical_edges_checked'] != lossless['raw_facet_edges_expected']:
        errors.append('lossless endpoint edge count does not preserve all raw edges')
    if canonical['evidence_error_count'] or lossless['evidence_error_count']:
        errors.append('evidence verification errors present')
    if canonical['error_count'] or lossless['error_count']:
        errors.append('endpoint edge-set mismatch errors present')
    if lossless['identity_error_count'] or not lossless['ok']:
        errors.append('lossless verification is not clean')
    if canonical['identity_collision_endpoint_count'] == 0:
        errors.append('canonical arm did not expose expected identity collisions')
    if canonical['input_row_byte_digest_sha256'] != lossless['input_row_byte_digest_sha256']:
        errors.append('input row byte digest mismatch')
    if canonical['expected_evidence_quote_digest_sha256'] != lossless['expected_evidence_quote_digest_sha256']:
        errors.append('expected evidence quote digest mismatch')
    result = {
        'schema_version': 'quest-collision-case-check-v1',
        'docs_affected': case['docs_affected'],
        'derived_lost_edges': expected_loss,
        'canonical': {
            'edges': canonical['canonical_edges_checked'],
            'raw_expected': canonical['raw_facet_edges_expected'],
            'edge_loss': canonical['raw_facet_edges_expected'] - canonical['canonical_edges_checked'],
            'identity_collision_endpoint_count': canonical['identity_collision_endpoint_count'],
            'identity_collision_pair_count': canonical['identity_collision_pair_count'],
            'evidence_checked': canonical['evidence_checked'],
            'ok': canonical['ok'],
        },
        'lossless': {
            'edges': lossless['canonical_edges_checked'],
            'raw_expected': lossless['raw_facet_edges_expected'],
            'identity_error_count': lossless['identity_error_count'],
            'evidence_checked': lossless['evidence_checked'],
            'ok': lossless['ok'],
        },
        'input_row_byte_digest_sha256': lossless['input_row_byte_digest_sha256'],
        'expected_evidence_quote_digest_sha256': lossless['expected_evidence_quote_digest_sha256'],
        'errors': errors,
        'ok': not errors,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    print(json.dumps(result, indent=2, sort_keys=True))
    if errors:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
