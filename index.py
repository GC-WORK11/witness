"""Vercel serverless entry: witness engine over a bundled HydraDB sidecar.

Cold start: copy the bundled store snapshot to writable /tmp scratch, boot
graph-node loopback through the bundled ld-linux/glibc, then serve the real
witness engine app. Read-only bundle constraint satisfied: all writes go to
/tmp. Visitor corrections are request-scoped overlays; the snapshot is never
mutated, so cold restarts serve identical judge replay."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hydra_sidecar import ensure_running, cold_start_ms, BOLT_PORT

state = ensure_running()
os.environ['WITNESS_HYDRADB_URI'] = state['bolt']
os.environ['WITNESS_HYDRADB_TOKEN_FILE'] = state['token_file']
os.environ.setdefault('WITNESS_GRAPH_NAMESPACE', 'witness-demo-v7')
os.environ.setdefault('WITNESS_NATIVE', '1')
# two-store architecture: catalog snapshot is read-only (restored stores cannot write on
# the local object provider); all firstcall mutable state lives on the fresh scratch store.
os.environ['WITNESS_FC_HYDRADB_URI'] = state['fc_bolt']
os.environ['WITNESS_FC_HYDRADB_TOKEN_FILE'] = state['fc_token_file']

from witness_engine.api import app  # noqa: F401,E402


@app.get('/v1/deployment-meta')
async def deployment_meta():
    on_vercel = bool(os.environ.get('VERCEL'))
    return {
        'deployment': 'vercel-serverless-sidecar' if on_vercel else 'local-dev-sidecar',
        'cold_start_ms': cold_start_ms(),
        'bolt_port': BOLT_PORT,
        'fc_store': 'dedicated-read-write-scratch',
        'fc_store_persistence': 'process-scoped: the scratch store is wiped on engine restart; registry records re-fetch live on demand',
    }


# local-harness convenience: serve the static bundle when public/ is present.
# Vercel serves public/ at the platform edge; mounting it there would bypass the CDN.
_public_candidates = (os.path.join(HERE, 'public'), os.path.join(os.path.dirname(HERE), 'public'))
_public = next((p for p in _public_candidates if os.path.isdir(p)), None)
if _public and not os.environ.get('VERCEL'):
    from fastapi.staticfiles import StaticFiles
    app.mount('/', StaticFiles(directory=_public, html=True), name='static')
