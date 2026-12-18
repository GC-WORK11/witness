#!/bin/sh
# Assemble the exact runtime layout the Vercel Python entrypoint expects.
# The large Hydra binary/store bundle is downloaded during the build so the
# source upload stays small; the release asset hash is pinned here.
set -eu
cd "$(dirname "$0")/.."

HYDRA_URL="https://github.com/GC-WORK11/witness/releases/download/v1.0.0-final6/hydra-bundle.tar.gz"
HYDRA_SHA256="557664b797bed91c85a99f1781bf77747a485ad12b418913ca9b81eab436798a"
HYDRA_TAR="${TMPDIR:-/tmp}/witness-hydra-bundle.tar.gz"

rm -rf hydra public witness snapshot_identity.py

echo "downloading pinned hydra bundle"
curl -fL --retry 3 --connect-timeout 15 -o "$HYDRA_TAR" "$HYDRA_URL"
echo "$HYDRA_SHA256  $HYDRA_TAR" | sha256sum -c -
tar -xzf "$HYDRA_TAR" -C .
rm -f "$HYDRA_TAR"

test -x hydra/graph-node
test -f hydra/lib/ld-linux-x86-64.so.2
test -d hydra/store

# Runtime python package layout: index.py at the repo root imports witness_engine
# directly and the SDK package as `witness`.
cp -R witness-sdk/witness witness
cp scripts/snapshot_identity.py snapshot_identity.py

# Static runtime layout mirrors deploy/Dockerfile exactly.
mkdir public
cp apps/index.html public/playground.html
cp apps/app.html apps/app.js apps/films-data.js apps/api-client.js apps/config.js apps/witness.js apps/graphviz.js public/
cp -r apps/verdict public/verdict
cp apps/site/index.html public/index.html
cp -r apps/site/assets public/assets
mkdir public/site
cp -r apps/site/. public/site/

echo "vercel runtime assembled"
