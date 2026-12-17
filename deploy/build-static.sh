#!/bin/sh
# Assemble the static frontend exactly as deploy/Dockerfile lays it out.
set -eu
cd "$(dirname "$0")/.."

rm -rf public
mkdir public
cp apps/index.html public/playground.html
cp apps/app.html apps/app.js apps/films-data.js apps/api-client.js apps/config.js apps/witness.js apps/graphviz.js public/
cp -r apps/verdict public/verdict
cp apps/site/index.html public/index.html
cp -r apps/site/assets public/assets
mkdir public/site
cp -r apps/site/. public/site/
