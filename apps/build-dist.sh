#!/bin/sh
# production package: ONLY the files a deployment needs. fixtures/, harnesses, captures,
# dev scripts and documentation are excluded by construction — the package can never serve
# fixture data, synthetic comparisons, or stale deployment notes.
set -e
cd "$(dirname "$0")"
rm -rf dist
mkdir dist
cp index.html app.html app.js witness.js api-client.js config.js dist/
cp -r verdict dist/
cp -r site dist/
# graphviz.js ships when present — the evidence-graph hooks no-op without it, but a
# partially-copied package must never 404 a file the pages reference
[ -f graphviz.js ] && cp graphviz.js dist/
echo "dist built: $(ls dist | tr '\n' ' ')"
