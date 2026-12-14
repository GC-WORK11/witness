#!/usr/bin/env python3
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extract_facets_portable as e  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--generated', required=True)
ap.add_argument('--pinned', required=True)
args = ap.parse_args()
result = e.compare_semantic(args.generated, args.pinned)
result['generated_sha256'] = e.sha_file(args.generated)
result['pinned_sha256'] = e.sha_file(args.pinned)
result['generated_semantic_sha256_rows_ordered'] = e.semantic_file_digest(args.generated)[0]
result['pinned_semantic_sha256_rows_ordered'] = e.semantic_file_digest(args.pinned)[0]
print(json.dumps(result, indent=2, sort_keys=True))
raise SystemExit(0 if result['semantic_equal'] else 2)
