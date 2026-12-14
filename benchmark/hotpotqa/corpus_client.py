"""Random-access HotpotQA corpus client: HTTP range reads against HF parquet shards,
local sqlite cache. Zero download duplication: fetches only the row groups actually needed."""
import os, urllib.request, io, json, sqlite3, threading
import pyarrow.parquet as pq

BASE = "https://huggingface.co/datasets/CohereLabs/beir-embed-english-v3/resolve/f018922a46a51388348a307ec2fef28019a33026/hotpotqa/corpus"
SHARD_SIZES = [2170669264, 2135271799, 2121660123, 2123236089, 2119066757, 493155240]
CACHE = os.path.join(os.environ.get('HOTPOTQA_LEGACY_DIR', os.path.join(os.getcwd(), 'data', 'hotpotqa-legacy')), 'rowgroup-cache')
os.makedirs(CACHE, exist_ok=True)

class HTTPRangeReader(io.RawIOBase):
    def __init__(self, url, size):
        self.url = url; self.size = size; self.pos = 0
    def readable(self): return True
    def seekable(self): return True
    def seek(self, pos, whence=0):
        if whence == 0: self.pos = pos
        elif whence == 1: self.pos += pos
        else: self.pos = self.size + pos
        return self.pos
    def tell(self): return self.pos
    def read(self, n=-1):
        if n is None or n < 0: n = self.size - self.pos
        n = min(n, self.size - self.pos)
        if n <= 0: return b''
        req = urllib.request.Request(self.url, headers={'Range': f'bytes={self.pos}-{self.pos+n-1}'})
        data = urllib.request.urlopen(req, timeout=180).read()
        self.pos += len(data)
        return data

_lock = threading.Lock()

def read_row_group(shard, rg, columns):
    """Read one row group with local disk cache. Returns pydict."""
    key = f's{shard}-rg{rg}-{"_".join(columns)}.json'
    path = os.path.join(CACHE, key)
    if os.path.exists(path):
        return json.load(open(path))
    url = f'{BASE}/{shard:04d}.parquet'
    r = HTTPRangeReader(url, SHARD_SIZES[shard])
    f = pq.ParquetFile(r)
    t = f.read_row_group(rg, columns=columns)
    d = t.to_pydict()
    with _lock:
        json.dump(d, open(path, 'w'))
    return d

def shard_meta(shard):
    path = os.path.join(CACHE, f's{shard}-meta.json')
    if os.path.exists(path):
        return json.load(open(path))
    url = f'{BASE}/{shard:04d}.parquet'
    r = HTTPRangeReader(url, SHARD_SIZES[shard])
    f = pq.ParquetFile(r)
    md = {'num_rows': f.metadata.num_rows, 'num_row_groups': f.metadata.num_row_groups,
          'rg_rows': [f.metadata.row_group(i).num_rows for i in range(f.metadata.num_row_groups)]}
    json.dump(md, open(path, 'w'))
    return md
