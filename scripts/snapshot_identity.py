"""Canonical snapshot identity generator — the ONE reproducible construction for both the
package release-identity and the repo evidence copy (chain-directed unification).

Construction, serialized exactly:
  for each file under the snapshot store dir, in sorted relpath order:
    digest.update(relpath.encode('utf-8'))
    digest.update(b'\\x00')
    digest.update(file_bytes)
    digest.update(b'\\x00')
  manifest_sha256 = digest.hexdigest()
The two NUL separators make the concatenation unambiguous (no relpath/content boundary
confusion). Count and bytes are reported alongside. Usage:
  python scripts/snapshot_identity.py <store_dir> -> json on stdout
"""
import hashlib, json, os, sys

def snapshot_identity(store_dir):
    files = []
    for root, _, fs in os.walk(store_dir):
        for f in fs:
            files.append(os.path.relpath(os.path.join(root, f), store_dir))
    files.sort()
    h = hashlib.sha256()
    nbytes = 0
    per_file = {}
    for rel in files:
        data = open(os.path.join(store_dir, rel), 'rb').read()
        fd = hashlib.sha256(data).hexdigest()
        per_file[rel] = fd
        h.update(rel.encode('utf-8')); h.update(b'\x00'); h.update(data); h.update(b'\x00')
        nbytes += len(data)
    if not files or nbytes == 0:
        # the empty-store sha256 of nothing is a valid hash of NOTHING — publishing it as a
        # snapshot identity certifies an empty store. refuse loudly instead.
        raise SystemExit(f'snapshot identity refused: {store_dir} holds {len(files)} files/{nbytes} bytes — an empty or invalid store cannot be a release snapshot')
    return {'manifest_sha256': h.hexdigest(), 'files': len(files), 'bytes': nbytes,
            'construction': 'sorted relpath, update(relpath utf8 + NUL + bytes + NUL)',
            'per_file_sha256': per_file}

if __name__ == '__main__':
    out = snapshot_identity(sys.argv[1])
    if '--no-per-file' in sys.argv:
        out.pop('per_file_sha256')
    print(json.dumps(out, indent=1))
