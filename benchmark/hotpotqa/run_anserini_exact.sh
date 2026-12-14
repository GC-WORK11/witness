#!/usr/bin/env bash
# Exact BM25 search wrapper: contents/title weighted 1/1, k1=.9 b=.4, lexical tie conversion.
set -euo pipefail
if [ "$#" -lt 5 ]; then echo "usage: run_anserini_exact.sh INDEX TOPICS_TSV OUT_PREFIX HITS THREADS [JAR]" >&2; exit 2; fi
INDEX="$1"; TOPICS="$2"; OUTPREFIX="$3"; HITS="$4"; THREADS="$5"; JAR="${6:-${ANSERINI_JAR:-}}"
if [ -z "$JAR" ]; then echo "ANSERINI_JAR or sixth argument required" >&2; exit 2; fi
mkdir -p "$(dirname "$OUTPREFIX")"
java -cp "$JAR" io.anserini.search.SearchCollection \
  -index "$INDEX" \
  -topics "$TOPICS" \
  -topicReader TsvString \
  -output "${OUTPREFIX}.trec" \
  -bm25 -bm25.k1 0.9 -bm25.b 0.4 \
  -hits "$HITS" -threads "$THREADS" \
  -fields contents=1.0 title=1.0 \
  -runtag bm25
python3 "$(dirname "$0")/convert_anserini_trec_exact.py" "${OUTPREFIX}.trec" "${OUTPREFIX}.topk.jsonl" --hits "$HITS" > "${OUTPREFIX}.convert.json"
