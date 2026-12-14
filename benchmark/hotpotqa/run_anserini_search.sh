#!/usr/bin/env bash
set -euo pipefail
split="$1"; outprefix="$2"; hits="${3:-100}"; threads="${4:-16}"; mode="${5:-bm25}"
JAR="${ANSERINI_JAR:-$HOME/.local/lib/python3.10/site-packages/pyserini/resources/jars/anserini-0.25.0-fatjar.jar}"
mkdir -p artifacts/anserini-hotpotqa
extra=()
tag=bm25
if [ "$mode" = rm3 ]; then
  fbdocs="${6:-10}"; fbterms="${7:-10}"; oqw="${8:-0.5}"
  extra=(-rm3 -rm3.fbDocs "$fbdocs" -rm3.fbTerms "$fbterms" -rm3.originalQueryWeight "$oqw")
  tag="rm3-d${fbdocs}-t${fbterms}-w${oqw}"
fi
java -cp "$JAR" io.anserini.search.SearchCollection \
  -index data/anserini-hotpotqa/index \
  -topics "data/anserini-hotpotqa/topics/${split}.tsv" \
  -topicReader TsvString \
  -output "${outprefix}.trec" \
  -bm25 -bm25.k1 0.9 -bm25.b 0.4 \
  -hits "$hits" -threads "$threads" \
  -fields contents=1.0 title=1.0 \
  "${extra[@]}" \
  -runtag "$tag"
python3 "$(dirname "$0")/convert_anserini_trec_to_topk.py" "${outprefix}.trec" "${outprefix}.topk.jsonl" > "${outprefix}.convert.json"
