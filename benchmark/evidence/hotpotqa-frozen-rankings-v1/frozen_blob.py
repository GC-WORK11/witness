#!/usr/bin/env python3
"""Lossless compressed-blob materialization for frozen ranking artifacts.

Frozen rankings ship in-repo as zstd-compressed blobs (`<name>.jsonl.zst`) to keep
the repository clonable (910 MiB uncompressed -> 87 MiB compressed). The original
sha256 digest is embedded in the filename and is the custody contract: a blob is
materialized to its plain `.jsonl` path only when the decompressed bytes hash
exactly to that digest. Decompression is streaming and deterministic; the
materialized file is a byte-exact cache and may be deleted freely.
"""
import hashlib, os, subprocess, sys

class FrozenBlobError(Exception):
    pass

def blob_digest(name):
    if 'sha256-' not in name:
        raise FrozenBlobError(f'no embedded digest in {name}')
    return name.split('sha256-')[1].split('.')[0]

def materialize(root, rel, expect=None):
    """Ensure the plain artifact exists with exact original bytes; return its path.
    expect: explicit sha256 digest (e.g. from an external manifest); when omitted the
    digest embedded in the filename (sha256-<digest>...) is used."""
    plain = os.path.join(root, rel)
    if expect is None:
        expect = blob_digest(rel)
    def digest_ok(p):
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for b in iter(lambda: f.read(1 << 22), b''):
                h.update(b)
        return h.hexdigest() == expect
    if os.path.exists(plain):
        if digest_ok(plain):
            return plain
        raise FrozenBlobError(f'existing {rel} fails embedded digest; refusing to overwrite — delete it manually if corrupt')
    zst = plain + '.zst'
    if not os.path.exists(zst):
        raise FrozenBlobError(f'neither {rel} nor {rel}.zst present in {root}')
    tmp = plain + '.tmp-materialize'
    h = hashlib.sha256()
    proc = subprocess.Popen(['zstd', '-dc', zst], stdout=subprocess.PIPE)
    with open(tmp, 'wb') as out:
        while True:
            chunk = proc.stdout.read(1 << 22)
            if not chunk:
                break
            out.write(chunk)
            h.update(chunk)
    rc = proc.wait()
    if rc != 0:
        os.unlink(tmp)
        raise FrozenBlobError(f'zstd decompress of {rel}.zst exited {rc}')
    got = h.hexdigest()
    if got != expect:
        os.unlink(tmp)
        raise FrozenBlobError(f'decompressed digest {got} != embedded {expect} for {rel} — blob corrupt or mislabeled')
    os.replace(tmp, plain)
    return plain

def materialize_all(root, names):
    return {n: materialize(root, n) for n in names}

if __name__ == '__main__':
    root = os.path.dirname(os.path.abspath(__file__))
    for n in sys.argv[1:]:
        print(materialize(root, n))
