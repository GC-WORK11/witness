"""HydraDB sidecar lifecycle for serverless cold starts.

On first use: copy the bundled store to writable scratch, spawn graph-node with
bundled libs, wait for readyz. Subsequent invocations reuse the running process."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
import urllib.request

def _default_bundle():
    here = os.path.dirname(os.path.abspath(__file__))
    # Docker/package layout: api/hydra_sidecar.py beside ../hydra.
    # Vercel root-entrypoint layout: hydra_sidecar.py beside ./hydra.
    for cand in (os.path.join(here, '..', 'hydra'), os.path.join(here, 'hydra')):
        if os.path.exists(os.path.join(cand, 'graph-node')):
            return os.path.abspath(cand)
    return os.path.abspath(os.path.join(here, '..', 'hydra'))


BUNDLE = os.environ.get('WITNESS_HYDRA_BUNDLE', _default_bundle())
SCRATCH = os.environ.get('WITNESS_HYDRA_SCRATCH', '/tmp/hydra-live')
import random as _random
_default_port = _random.randint(20000, 59999)
BOLT_PORT = int(os.environ.get('WITNESS_HYDRA_PORT', str(_default_port)))
ADMIN_PORT = BOLT_PORT + 2000

_state: dict = {}


def ensure_running() -> dict:
    if _state.get('ready'):
        proc = _state.get('proc')
        if proc is not None and proc.poll() is None:
            return _state
        # sidecar died under a reused container: cold-reboot in-place rather than
        # serving connection-refused for the rest of the container lifetime
        _state.clear()
        import shutil as _sh
        if os.path.exists(os.path.join(SCRATCH, 'store')):
            pass  # store copy survives; graph-node recovers from it
    t0 = time.perf_counter()
    store_src = os.path.join(BUNDLE, 'store')
    store_dst = os.path.join(SCRATCH, 'store')
    cache_dst = os.path.join(SCRATCH, 'cache')
    # multi-generation guard: a restarted app process must never stack a second writer
    # generation on the same stores — writer fencing correctly rejects the stale ones
    # and the leak confuses every write path. prior pids are recorded per boot and
    # killed before respawning; in production containers this is a no-op.
    pidfile = os.path.join(SCRATCH, 'node-pids')
    if os.path.exists(pidfile):
        for line in open(pidfile):
            try:
                os.kill(int(line.strip()), 9)
            except Exception:
                pass
        os.unlink(pidfile)
        # a killed prior generation can hold the fc writer fence; the fc scratch store
        # is ephemeral by design, so rebuilding it is cheaper and safer than fencing recovery.
        fc_root_cleanup = os.path.join(SCRATCH, 'fc')
        if os.path.exists(fc_root_cleanup):
            shutil.rmtree(fc_root_cleanup, ignore_errors=True)
    # digest-keyed boot copy: the scratch catalog is valid ONLY if it provably derives from
    # the packaged store of THIS release. hashing the live API metadata cannot detect a stale
    # scratch surviving an upgrade — the copy receipt binds the packaged manifest digest, and
    # a missing/mismatched receipt forces a full verified recopy. copies go through a temp dir
    # plus atomic rename so a killed boot never leaves a partial store masquerading as complete.
    # use the SAME snapshot_identity manifest hash the release identity pins — the boot receipt
    # must be cross-verifiable against evidence/release-identity.json, not a divergent scheme.
    def _store_digest(root):
        try:
            import sys as _sys
            pkg_root = os.path.dirname(BUNDLE)
            if pkg_root not in _sys.path:
                _sys.path.insert(0, pkg_root)
            from snapshot_identity import snapshot_identity as _si
            return _si(root)['manifest_sha256']
        except Exception:
            import hashlib as _hl
            h = _hl.sha256()
            for dirpath, _dirs, files in sorted(os.walk(root)):
                for fn in sorted(files):
                    fp = os.path.join(dirpath, fn)
                    rel = os.path.relpath(fp, root)
                    h.update(rel.encode())
                    with open(fp, 'rb') as _fh:
                        while True:
                            chunk = _fh.read(1 << 20)
                            if not chunk:
                                break
                            h.update(chunk)
            return h.hexdigest()
    pkg_digest = _store_digest(store_src)
    receipt_path = os.path.join(SCRATCH, 'store-copy-receipt.json')
    copy_valid = False
    if os.path.exists(store_dst) and os.path.exists(receipt_path):
        try:
            import json as _jj
            receipt = _jj.load(open(receipt_path))
            copy_valid = (receipt.get('packaged_store_digest') == pkg_digest
                          and receipt.get('copy_complete') is True)
        except Exception:
            copy_valid = False
    if not copy_valid:
        if os.path.exists(store_dst):
            shutil.rmtree(store_dst, ignore_errors=True)
        os.makedirs(SCRATCH, exist_ok=True)
        tmp_dst = os.path.join(SCRATCH, '.store-copy-in-progress')
        shutil.rmtree(tmp_dst, ignore_errors=True)
        shutil.copytree(store_src, tmp_dst)
        os.replace(tmp_dst, store_dst)
        copied_digest = _store_digest(store_dst)
        import json as _jj2
        with open(receipt_path, 'w') as _rf:
            _jj2.dump({'packaged_store_digest': pkg_digest, 'copied_digest': copied_digest,
                       'copy_complete': copied_digest == pkg_digest, 'verified_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}, _rf)
        if copied_digest != pkg_digest:
            raise RuntimeError('scratch store copy verification failed: digest mismatch after copy')
    os.makedirs(cache_dst, exist_ok=True)
    # tokens never ship in the bundle: generated fresh local-only per cold start
    proc, token_file = _spawn_node(store_dst, cache_dst, SCRATCH, BOLT_PORT, 'node-1', 'node')
    # second node on a fresh EMPTY scratch store: restored snapshots are read-only on the
    # local object provider (writer fencing), so all mutable state lives here instead.
    # firstcall visitor ingestion and any write path use this store exclusively.
    fc_root = os.path.join(SCRATCH, 'fc')
    os.makedirs(os.path.join(fc_root, 'store'), exist_ok=True)
    os.makedirs(os.path.join(fc_root, 'cache'), exist_ok=True)
    fc_proc, fc_token_file = _spawn_node(os.path.join(fc_root, 'store'), os.path.join(fc_root, 'cache'),
                                         fc_root, BOLT_PORT + 100, 'node-2', 'fc-node')
    with open(pidfile, 'w') as pf:
        pf.write(f'{proc.pid}\n{fc_proc.pid}\n')
    _state.update({
        'ready': True, 'proc': proc, 'fc_proc': fc_proc,
        'bolt': f'bolt://127.0.0.1:{BOLT_PORT}',
        'token_file': token_file,
        'fc_bolt': f'bolt://127.0.0.1:{BOLT_PORT + 100}',
        'fc_token_file': fc_token_file,
        'cold_start_ms': int((time.perf_counter() - t0) * 1000),
    })
    return _state


def _spawn_node(store_path: str, cache_path: str, root: str, bolt_port: int, node_id: str, log_name: str):
    import secrets
    token_file = os.path.join(root, 'auth-token')
    if not os.path.exists(token_file):
        with open(token_file, 'w') as tf:
            tf.write(secrets.token_urlsafe(30))
    env = dict(os.environ)
    env.update({
        'CLOUD_PROVIDER': 'local',
        'LOCAL_PATH': store_path,
        'GRAPH_NAMESPACE': 'demotest',
        'GRAPH_ID': 'default',
        'GRAPH_CELL_ID': 'cell-0',
        'GRAPH_CELLS': 'cell-0',
        'GRAPH_DATA_PATH': 'data',
        'GRAPH_ALLOW_PLAINTEXT': 'true',
        'GRAPH_AUTH_TOKEN_FILE': token_file,
        'GRAPH_DATA_CACHE_BYTES': '67108864',
        'GRAPH_DATA_CACHE_DIR': cache_path,
        'GRAPH_NODE_ID': node_id,
        'GRAPH_BOLT_ADDR': f'127.0.0.1:{bolt_port}',
        'GRAPH_ADVERTISED_BOLT_ADDR': f'127.0.0.1:{bolt_port}',
        'GRAPH_BOLT_NODE_ADDRESSES': f'{node_id}=127.0.0.1:{bolt_port}',
        'GRAPH_HTTP_ADDR': f'127.0.0.1:{bolt_port + 1000}',
        'GRAPH_ADMIN_ADDR': f'127.0.0.1:{bolt_port + 2000}',
        'GRAPH_SPARSE_KERNEL': 'adjacency',
        'GRAPH_USAGE_REPORT_ENABLED': 'false',
        'RUST_MIN_STACK': '33554432',
        'RUST_LOG': 'warn',
    })
    ld = os.path.join(BUNDLE, 'lib', 'ld-linux-x86-64.so.2')
    logf = open(os.path.join(root, f'{log_name}.log'), 'w')
    proc = subprocess.Popen(
        [ld, '--library-path', os.path.join(BUNDLE, 'lib'), os.path.join(BUNDLE, 'graph-node')],
        env=env, stdout=logf, stderr=subprocess.STDOUT,
    )
    deadline = time.perf_counter() + 30
    admin_port = bolt_port + 2000
    while time.perf_counter() < deadline:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{admin_port}/readyz', timeout=1) as r:
                if r.status == 200:
                    break
        except Exception:
            pass
        if proc.poll() is not None:
            raise RuntimeError(f'graph-node {node_id} exited during boot; see {log_name}.log in {root}')
        time.sleep(0.2)
    else:
        raise RuntimeError(f'graph-node {node_id} not ready within 30s')
    return proc, token_file


def cold_start_ms() -> int | None:
    return _state.get('cold_start_ms')
