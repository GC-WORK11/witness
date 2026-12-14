#!/bin/bash
set -e
export WITNESS_HYDRA_SCRATCH=$(mktemp -d)
cd /app/api
exec python -m uvicorn index:app --host 0.0.0.0 --port ${PORT:-10000}
