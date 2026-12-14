"""Pin common release identifiers across the running deployment: installed SDK module hashes,
wheel sha, API process identity, graph-node binary sha, snapshot store identity, namespace.
Usage: python scripts/pin_release_identity.py <base_url> [--pkg-dir /tmp/witness-vercel-pkg]"""
import hashlib
import json
import os
import subprocess
import sys
import urllib.request

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

def main():
    base = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8021'
    pkg = '/tmp/witness-vercel-pkg'
    if '--pkg-dir' in sys.argv:
        pkg = sys.argv[sys.argv.index('--pkg-dir') + 1]
    ident = {'base': base}

    # graph-node binary identity
    gn = os.path.join(pkg, 'hydra', 'graph-node')
    if os.path.exists(gn):
        ident['graph_node_sha256'] = sha256_file(gn)
        ident['graph_node_bytes'] = os.path.getsize(gn)

    # snapshot store identity: byte-content hash of every regular file in deterministic order.
    # paths+sizes alone cannot detect in-place corruption of equal length, so bytes are hashed.
    store = os.path.join(pkg, 'hydra', 'store')
    si = os.path.join(pkg, 'snapshot_identity.py')
    if os.path.isdir(store) and os.path.exists(si):
        # single canonical construction: same implementation the release identity and the
        # runtime harness use — never a parallel digest that can silently diverge.
        out = subprocess.run([sys.executable, si, os.path.join('hydra', 'store'), '--no-per-file'],
                             capture_output=True, text=True, cwd=pkg, timeout=300)
        snap = json.loads(out.stdout)
        ident['snapshot_manifest_sha256'] = snap['manifest_sha256']
        ident['snapshot_files'] = snap['files']
        ident['snapshot_bytes'] = snap['bytes']
        ident['snapshot_hash_method'] = 'snapshot_identity.py canonical construction'
    elif os.path.isdir(store):
        ident['snapshot_error'] = 'snapshot_identity.py missing — refusing to compute a divergent parallel digest'

    # bundled SDK file hashes vs wheel contents
    sdk_dir = os.path.join(pkg, 'api', 'witness')
    if os.path.isdir(sdk_dir):
        files = {}
        for root, _, fns in os.walk(sdk_dir):
            if '__pycache__' in root:
                continue
            for fn in sorted(fns):
                if fn.endswith('.py') or fn.endswith('.so'):
                    fp = os.path.join(root, fn)
                    files[os.path.relpath(fp, sdk_dir)] = sha256_file(fp)[:16]
        ident['bundled_sdk_file_hashes'] = files
        ident['bundled_sdk_tree_sha256'] = hashlib.sha256(
            json.dumps(files, sort_keys=True).encode()).hexdigest()

    # static asset hashes actually served by the package
    public = os.path.join(pkg, 'public')
    if os.path.isdir(public):
        assets = {}
        for fn in sorted(os.listdir(public)):
            fp = os.path.join(public, fn)
            if os.path.isfile(fp) and fn.endswith(('.html', '.js', '.css')):
                assets[fn] = sha256_file(fp)[:16]
        ident['static_asset_hashes'] = assets

    # api process identity
    try:
        out = subprocess.run(['pgrep', '-af', 'uvicorn'], capture_output=True, text=True).stdout
        ident['api_processes'] = [l.strip() for l in out.splitlines() if 'uvicorn' in l][:4]
    except Exception:
        pass

    # runtime identity from the deployment itself
    try:
        with urllib.request.urlopen(base + '/v1/deployment-meta', timeout=15) as r:
            ident['deployment_meta'] = json.loads(r.read())
    except Exception as e:
        ident['deployment_meta_error'] = str(e)[:120]
    try:
        req = urllib.request.Request(base + '/v1/health')
        with urllib.request.urlopen(req, timeout=15) as r:
            ident['health'] = json.loads(r.read())
    except Exception as e:
        ident['health_error'] = str(e)[:120]

    print(json.dumps(ident, indent=1, sort_keys=True))
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'evidence', 'release-identity.json')
    with open(out, 'w') as f:
        json.dump(ident, f, indent=1, sort_keys=True)
    print('written:', out, file=sys.stderr)

main()
