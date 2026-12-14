#!/bin/bash
set -e
pkill -f graph-node 2>/dev/null || true
sleep 2
rm -rf ~/witness-chain/pkg-r18/hydra/store/data ~/witness-chain/cache-rebuild3
mkdir -p ~/witness-chain/pkg-r18/hydra/store/data ~/witness-chain/cache-rebuild3
export CLOUD_PROVIDER=local LOCAL_PATH=~/witness-chain/pkg-r18/hydra/store GRAPH_NAMESPACE=demotest GRAPH_ID=default GRAPH_CELL_ID=cell-0 GRAPH_CELLS=cell-0 GRAPH_DATA_PATH=data GRAPH_ALLOW_PLAINTEXT=true GRAPH_AUTH_TOKEN_FILE=~/witness-chain/hydradb-preflight/auth-token GRAPH_DATA_CACHE_BYTES=67108864 GRAPH_DATA_CACHE_DIR=~/witness-chain/cache-rebuild3
BUNDLE=~/witness-chain/pkg-r18/hydra
$BUNDLE/lib/ld-linux-x86-64.so.2 --library-path $BUNDLE/lib $BUNDLE/graph-node > /tmp/rebuild-node4.log 2>&1 &
NODEPID=$!
sleep 8
ss -ltn | grep 7687 > /dev/null && echo "node up" || { echo "NODE FAILED"; exit 1; }
export PYTHONPATH=~/witness-chain/pkg-r18/api
export WITNESS_BOLT=bolt://127.0.0.1:7687
export WITNESS_CHAIN_DIR=~/witness-chain
export FIRSTPARTY_SIDECAR_DIR=~/witness-chain/pkg-r18/api/data/ingested-sources-seed
export FIRSTPARTY_REPORT=~/witness-chain/pkg-r18/api/data/firstparty-ingest-report.json
mkdir -p ~/witness-chain/pkg-r18/api/data/ingested-sources-seed
~/witness-chain/venv311/bin/python ~/repos/witness/scripts/ingest_demo_v7_expand.py 2>&1 | tail -3
~/witness-chain/venv311/bin/python ~/repos/witness/scripts/ingest_firstparty_credits.py 2>&1 | tail -4
kill $NODEPID 2>/dev/null || true
echo FULL-REBUILD2-COMPLETE
