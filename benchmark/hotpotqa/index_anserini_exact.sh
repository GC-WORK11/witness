#!/usr/bin/env bash
set -euo pipefail
if [ "$#" -lt 4 ]; then echo "usage: index_anserini_exact.sh COLLECTION_DIR INDEX_DIR THREADS JAR" >&2; exit 2; fi
COLLECTION="$1"; INDEX="$2"; THREADS="$3"; JAR="$4"
mkdir -p "$(dirname "$INDEX")"
java -cp "$JAR" io.anserini.index.IndexCollection \
  -collection JsonCollection \
  -input "$COLLECTION" \
  -index "$INDEX" \
  -generator DefaultLuceneDocumentGenerator \
  -threads "$THREADS" -storeDocvectors -fields title
