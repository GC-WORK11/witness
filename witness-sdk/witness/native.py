"""ctypes binding to the witness native engine. Never silently substitutes:
if the library is absent or the ABI mismatches, NativeUnavailable is raised
unless the caller explicitly opts into the pure-Python fallback."""
from __future__ import annotations

import ctypes
import os
from ctypes import POINTER, c_int32, c_int64, c_size_t, c_uint32, c_uint8

EXPECTED_ABI = 1


class NativeUnavailable(RuntimeError):
    pass


class WnPostingList(ctypes.Structure):
    _fields_ = [
        ('candidates', POINTER(c_int64)), ('n', c_size_t),
        ('proof_index', POINTER(c_int64)),
        ('proof_assertions', POINTER(c_int64)),
        ('proof_rows', POINTER(c_int64)),
    ]


class WnPostingListOut(ctypes.Structure):
    _fields_ = [
        ('candidates', POINTER(c_int64)), ('n', c_size_t),
        ('proof_index', POINTER(c_int64)),
        ('proof_assertions', POINTER(c_int64)),
        ('proof_rows', POINTER(c_int64)),
        ('proof_cap_assertions', c_size_t),
    ]


def _load() -> ctypes.CDLL:
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (
        os.environ.get('WITNESS_NATIVE_LIB', ''),
        os.path.join(here, 'libwitness_native.so'),
        os.path.join(here, '..', 'native', 'libwitness_native.so'),
    ):
        if cand and os.path.exists(cand):
            return ctypes.CDLL(cand)
    raise NativeUnavailable('libwitness_native.so not found; set WITNESS_NATIVE_LIB or install witness-sdk with native artifacts')


def load_engine() -> ctypes.CDLL:
    lib = _load()
    lib.witness_abi_version.restype = c_uint32
    abi = lib.witness_abi_version()
    if abi != EXPECTED_ABI:
        raise NativeUnavailable(f'ABI mismatch: library reports {abi}, binding expects {EXPECTED_ABI}')
    for fn, restype in (('wn_intersect', c_int32), ('wn_difference', c_int32),
                        ('wn_select_affected', c_int32), ('wn_support_delta', c_int32)):
        getattr(lib, fn).restype = restype
    return lib


class Interner:
    """Deterministic string→int64 interning shared across one evaluation."""

    def __init__(self) -> None:
        self.ids: dict[str, int] = {}
        self.strings: list[str] = []

    def intern(self, s: str) -> int:
        i = self.ids.get(s)
        if i is None:
            i = len(self.strings)
            self.ids[s] = i
            self.strings.append(s)
        return i

    def lookup(self, i: int) -> str:
        return self.strings[i]


def _arr64(values) -> tuple:
    arr = (c_int64 * max(len(values), 1))()
    for i, v in enumerate(values):
        arr[i] = v
    return arr


def make_posting(candidates_sorted: list[int], proofs: list[list[tuple[int, int]]]):
    """candidates_sorted: sorted interned ids; proofs[i]: list of (assertion_int, row_int) per candidate."""
    cand = _arr64(candidates_sorted)
    idx = [0]
    assertions: list[int] = []
    rows: list[int] = []
    for pr in proofs:
        for a, r in pr:
            assertions.append(a)
            rows.append(r)
        idx.append(len(assertions))
    pl = WnPostingList()
    pl.candidates = cand
    pl.n = len(candidates_sorted)
    pl.proof_index = _arr64(idx)
    pl.proof_assertions = _arr64(assertions)
    pl.proof_rows = _arr64(rows)
    return pl, (cand, idx, assertions, rows)


def native_intersect(lib, pa: WnPostingList, pb: WnPostingList):
    cap = int(pa.proof_index[pa.n]) + int(pb.proof_index[pb.n])
    ncap = min(pa.n, pb.n)
    out = WnPostingListOut()
    oc = _arr64([0] * max(ncap, 1))
    oi = _arr64([0] * (max(ncap, 1) + 1))
    oa = _arr64([0] * max(cap, 1))
    orr = _arr64([0] * max(cap, 1))
    out.candidates = oc
    out.proof_index = oi
    out.proof_assertions = oa
    out.proof_rows = orr
    out.proof_cap_assertions = cap
    written = c_size_t(0)
    rc = lib.wn_intersect(ctypes.byref(pa), ctypes.byref(pb), ctypes.byref(out), ctypes.byref(written))
    if rc != 0:
        raise NativeUnavailable(f'wn_intersect rc={rc}')
    n = written.value
    survivors = [oc[i] for i in range(n)]
    proofs = []
    for i in range(n):
        p0, p1 = oi[i], oi[i + 1]
        proofs.append([(oa[j], orr[j]) for j in range(p0, p1)])
    return survivors, proofs
